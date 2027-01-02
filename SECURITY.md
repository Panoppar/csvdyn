# SECURITY.md -- csvdyn (Phase 1)

## Scope of this document

Phase 1 of csvdyn is a **local-only** desktop tool. It reads a CSV file
from disk, hashes/formats columns according to `config/rules.yaml`, and
writes output files to a local folder. **It never uploads anything and
never opens a network connection.** Uploading to SeaweedFS/S3 is Phase 2
and is explicitly out of scope -- no upload code exists anywhere in this
codebase (see "Phase 2" section below).

## Threat model

**csvdyn protects against accidental mistakes**, not against a
determined attacker who already has access to the machine or the output
files:

- A staff member forgetting to hash a column, or picking the wrong file
  type -> blocked by the policy gate (see below): no output is written
  unless every required column is actually hashed.
- A rule being edited to accidentally disable hashing -> the rules file
  lives in the installation folder as a read-only config; end users have
  no screen to edit it.
- A corrupted/partial output file appearing in the output folder -> all
  writes are atomic (temp file + rename); nothing partial is ever visible.

**csvdyn does NOT protect against:**

- A user who intentionally works around it on their own machine (for
  example, opening the raw source file directly, or disabling an
  antivirus/DLP control). That is outside what a desktop app can enforce.
- A user manually copying the *raw, unprocessed* source CSV elsewhere
  (email, USB drive, personal cloud storage). **csvdyn has no way to stop
  this.** It must be handled by hospital policy and tooling (DLP, web
  filtering, USB policy, email attachment scanning) -- not by this
  application.
- Anyone with access to the *output* files and knowledge of how csvdyn
  hashes values (see "Hashing is not anonymization" below).

## A1-A7: assumptions from the spec, and their limits

- **A1 (target machine):** Windows 10/11 64-bit, standard user (no admin
  rights), no Python preinstalled. Shipped as a PyInstaller one-folder
  build; no system-wide install, no services, no scheduled tasks.
- **A2 (network):** the host machine may have internet access, but
  csvdyn itself never uses it. Enforced by: no network-client dependency
  in `requirements.lock` (no `requests`, `boto3`, etc.), and an automated
  test (`tests/test_security_no_network.py`) that patches
  `socket.socket.connect` / `socket.create_connection` to raise, then runs
  the entire read -> transform -> policy -> write pipeline through that
  patch. The test passing proves no connection attempt occurred during
  that run.
- **A3 (data volume):** designed for files up to ~50 MB / ~100,000 rows,
  processed a few files at a time. The implementation loads one file into
  memory at a time, which is adequate at this scale but would need
  streaming for much larger files -- out of scope for Phase 1.
- **A4 (no pepper/secret -- the core design decision):** there is no
  secret key, pepper, environment variable, or keyring/Credential Manager
  entry anywhere in this program. The "deterministic" hashing mode
  derives its salt only from non-secret values:

  ```
  salt = SHA-256("csvdyn:" + salt_label + ":" + column_name)[:16]
  ```

  `salt_label` (default `v1`) lives in `config/rules.yaml`, in plain
  text, as policy config -- not a secret. This means the same input value
  in the same column hashes to the same output on every machine, with
  zero key provisioning, which is exactly what "compare across
  files/machines without any setup" requires.

  **Trade-off, stated plainly: this is NOT anonymization.** HN is a
  low-entropy value. Anyone who has (a) an output file and (b) knowledge
  of how csvdyn hashes (which is in this public repository) can
  brute-force the entire space of plausible HNs and match them to hashes
  by just re-running the same computation. Argon2id's cost parameters
  make each guess slow, but they do not make the guess impossible -- a
  small search space is still a small search space.

  (As of the `appointment_list` rule's current revision, `name`, `phone`,
  `nok_phone` and `nok_name` are no longer hashed into the output at all
  -- they are dropped outright, see A9 below. `hn` is now the only
  column this guessability trade-off actually applies to.)

  **Consequence: output files must still be treated and access-controlled
  as personal data**, not as de-identified/anonymous data. They remove
  *display* of the raw value, not its determinability.

  **Safer alternatives for a future phase** (not implemented now, by
  design -- see spec section 3.3):
  - Add a pepper/secret back in, provisioned per-deployment (reintroduces
    key-management burden, which Phase 1 explicitly avoids).
  - Replace hashing with a random token + a separate, access-controlled
    lookup table (tokenization) -- breaks the "guessable from the hash
    alone" property, at the cost of needing a token vault.

- **A5 (users):** non-technical hospital staff. UI is Thai-only, the
  primary flow is select file -> one button -> done (2-3 clicks), and
  every error message is plain Thai text plus a short code for IT.
- **A6 (what "accidental mistakes" means, restated):** see Threat model
  above.
- **A7 (legal/PDPA):** csvdyn does not make legal/compliance decisions.
  The hospital's DPO decides those. Items the DPO should specifically
  review for this tool:
  1. Whether hashed-but-guessable output still counts as personal data
     under PDPA for retention/access-control purposes (recommendation:
     yes, treat it as such -- see A4 above).
  2. Who may access `%USERPROFILE%\Documents\csvdyn_output` and what
     folder permissions/encryption (e.g. BitLocker) are required on
     staff machines.
  3. Retention period for output files and for the local conversion
     history (`history.json`) and logs.
  4. Whether `salt_label` should ever be rotated, and what that means for
     comparing old vs. new hashes (rotating it intentionally breaks
     cross-batch comparison -- see "Hash scheme versioning" below).
  5. Whether dropping the `comment`, `name`, `phone`, `nok_phone` and
     `nok_name` columns entirely (see A8 and A9 below) is acceptable for
     every downstream use of this output, given that it means the output
     file can no longer be used to contact or identify a patient by name
     or phone number, only by the hashed `hn`.

- **A8 (added during implementation, not in the original spec):** the
  sample rule for `appointmentlist.csv` **drops the `comment` column
  entirely** rather than hashing or passing it through. Free-text fields
  can contain unstructured PII (e.g. a patient's name written inline)
  that cannot be reliably detected or hashed at the field level. Dropping
  it is the safer default; a future rule could instead redact or hash
  specific detected patterns in free text, but that is a much larger
  effort explicitly out of scope here.

- **A9 (added later, by request):** `name`, `phone`, `nok_phone` and
  `nok_name` are now **dropped entirely** from the `appointment_list`
  rule's output, rather than hashed. The rule's `must_hash` list was
  correspondingly reduced to `[hn]` -- it previously listed all five
  columns, but the policy gate ([policy.py](csvdyn/policy.py)
  `check_rule_has_required_hashing`) treats a declared-must-hash column
  that a rule doesn't emit as hashed at all (dropped or otherwise) as a
  failure (`E-POL-02`), so the two settings must always stay in sync:
  every column a rule drops must also be removed from that rule's
  `must_hash`, or no file will ever pass the policy gate.

  This is a stronger privacy posture than hashing for these four columns
  (dropped data cannot be brute-forced at all, unlike a guessable hash),
  but it is also a loss of functionality: the output file no longer
  carries a patient's name or any phone number in any form, only the
  hashed `hn` and non-identifying fields (`date`, `time`, `gender`, `age`,
  `status`). Anything downstream that needs to contact a patient or
  display their name cannot be built from this output; it would need the
  original source file instead, with its own existing access controls.

- **A10 (architecture change, required by the 14-file expansion below):**
  `must_hash` moved from a single global `policy.must_hash` list to a
  `must_hash` field on each individual rule ([config.py](csvdyn/config.py)
  `Rule.must_hash`). A single global list stopped making sense once
  rules were added for file types with entirely different column sets --
  several of them (`drugdispense_by_benefits`, `topdiagnosisreport`,
  `top10_diagnosis_ipd`) have no patient identifier at all, and a global
  `must_hash: [hn]` would have made every one of their files fail
  `E-POL-02` for lacking a column they were never supposed to have. Each
  rule now declares exactly the columns it must hash, independent of what
  any other rule requires.

- **A11 (VN/AN hashing, by explicit request):** every column shaped like
  a visit/admission number (`VN`, `AN`, `VN/AN`, `Revisit VN`) is hashed
  with **plain, unsalted SHA-256** (`mode: sha256` in
  [config/rules.yaml](config/rules.yaml), implemented in
  [hashing.py](csvdyn/hashing.py) `hash_value_sha256`), not Argon2id. This
  was applied as a blanket rule across every file that has such a column,
  including two files (`dischargedpatientlist.csv`'s `AN`,
  `Revisit72Hr.csv`'s `Revisit VN`) whose own per-file instructions didn't
  individually call out hashing that column -- the final instruction
  ("for every VN and AN use sha-256 to hash") is treated as overriding
  each file's own "keep as-is" default for that one column.

  **This is a weaker protection than the HN hashing above, not a
  stronger one.** SHA-256 has no cost factor at all (Argon2id's whole
  point is to make each guess deliberately slow); a VN/AN value space is
  brute-forced trivially fast compared to an HN hashed with Argon2id. If
  VN/AN values ever need the same guessability resistance as HN, they
  should move to the deterministic Argon2id mode instead -- this was
  implemented exactly as requested, not as a security recommendation.

- **A12 (`patientwaitingtimestatisticsop.csv`'s `Patient ID`):** hashed
  into the **same target column name `hn`**, with the same salt, as every
  other rule's `HN` column -- not into a separate `patient_id` target.
  This means a patient's hash here is identical to their `hn` hash in
  every other file's output, so the two are joinable. This follows the
  spec note "Hash Patient ID which probably HN" literally: if `Patient
  ID` in this file is NOT actually the same identifier space as `HN`
  elsewhere, this was the wrong call and it should hash into its own
  separate target instead to avoid an incorrect cross-file join.

- **A13 (age bucketing, added by request):** every plain `Age` column,
  across every rule that has one, now uses `action: age_group`
  ([age_groups.py](csvdyn/age_groups.py)) instead of passing the raw age
  through unchanged. A raw age in single-year granularity, combined with
  other columns in the same row (date, ward, diagnosis), can narrow a
  record down to a specific person even without a name; bucketing into
  bands (`00-04`, `05-09`, `10-14`, `15-17`, `18-22`, `23-29`, `30-39`,
  `40-49`, `50-59`, `60+`) trades that precision for a meaningfully
  larger anonymity set per bucket. A value that isn't a valid
  non-negative integer rejects the row (`E-ROW-AGE`) rather than passing
  through unbucketed.

- **A14 (`dischargedpatientlist.csv`'s `Age/Sex`):** this is a combined
  field (e.g. `"45/M"`), not a plain age, so it needed a new mechanism:
  `action: split_age_sex` fans one source column out into two output
  columns, `age` (bucketed per A13) and `sex` (kept as-is) -- the
  combined `age_sex` field itself never appears in the output at all.
  This assumes `"<age>/<sex>"` ordering with a `/` separator; if a real
  source file uses a different order or separator, [transform.py](csvdyn/transform.py)'s
  `_split_age_sex` needs updating, and a row that doesn't contain `/`
  currently rejects with `E-ROW-AGESEX` rather than guessing.

## Hash scheme versioning

The Argon2id parameters (`time_cost`, `memory_cost`, `parallelism`,
`hash_len`), `salt_label`, and `hash_scheme_version` are all recorded in
every manifest. **Changing any of them means old and new hashes are not
comparable** -- there is no migration path, by design; a changed
parameter set should be treated as producing an entirely new, unrelated
set of hashes.

## Policy gate (why no output can ever leak plaintext)

Before any byte is written to the output folder, `csvdyn/policy.py` runs
every check below, in order, and stops at the first failure. On any
failure: **zero output files are written** (any temp files used during
the check are deleted), and the user sees a short Thai message plus an
error code (e.g. `E-POL-03`) to report to IT.

1. The file's header must match a known rule. No match = no file is
   processed at all (code `E-POL-01`).
2. The matched rule must declare `hash` for every column listed in
   *that rule's own* `must_hash` (code `E-POL-02`; see A10 below --
   `must_hash` is per-rule, not a single global list, since different
   file types have entirely different sensitive columns).
3. Independently of what the rule *declares*, every actual output cell in
   a `must_hash` column must be empty or match the expected hash pattern
   -- this catches bugs in the transform step itself, not just
   misconfigured rules (code `E-POL-03`).
4. The ratio of rejected rows to input rows must not exceed
   `policy.max_reject_ratio` (default 5%) (code `E-POL-04`).
5. The output must contain no columns beyond what the rule explicitly
   lists (`unknown_columns: drop` is mandatory, not configurable to
   anything else) (code `E-POL-05`).

`config/rules.yaml` lives in the installation folder and is loaded
read-only. There is no in-app screen to edit it, specifically so a user
cannot accidentally (or otherwise) turn hashing off from the GUI.

## Logging and local history

- Log lines may only ever contain: timestamp, a truncated sha256,
  rule name, row counts, status, and a short error code. **Never a cell
  value, never a patient name.**
- Filenames are logged only if the `log_filenames` option is explicitly
  turned on (default: **off**), because a filename can itself carry
  identifying information.
- The manifest file written alongside each output **does** include the
  source filename (this is a mandatory manifest field per spec, separate
  from the `log_filenames` log setting) along with sha256s, rule name,
  config/hash-scheme versions, Argon2 parameters, `salt_label`, and row
  counts. It never contains any cell value.
- Local conversion history (`history.json`, under
  `%LOCALAPPDATA%\csvdyn\`) stores only sha256/status/timestamp (plus
  filename if `log_filenames` is on), and is used solely to warn the user
  "you already converted this file" before they reprocess it.
- Logs rotate at 2 MB with 3 backups, so they cannot grow unbounded.

## No network, enforced

- No network-client dependency exists in `requirements.lock` (no
  `requests`, `boto3`, `urllib3`-for-remote-calls, etc.).
- No telemetry, auto-update, version check, or crash reporter that sends
  data anywhere.
- `tests/test_security_no_network.py` patches `socket.socket.connect`
  and `socket.create_connection` to raise `AssertionError`, then runs the
  full read -> preview -> transform -> policy -> write pipeline through
  that patch. If the pipeline still completes successfully, no network
  call was attempted.

## Phase 2: what changes in the threat model once upload exists

Phase 1 deliberately has **zero upload code**. To make Phase 2 (uploading
released output to SeaweedFS/S3) possible without rewriting Phase 1:

- The only function allowed to turn "policy-approved data" into "bytes on
  disk" is `release_output()` in `csvdyn/release.py`. It returns a
  `ReleasedOutput` object (paths + sha256 + row counts + rule name) --
  **not** a bare path string. A Phase 2 upload step would take this
  object as its only input, so it can never be pointed at an arbitrary,
  unvalidated file.
- All transform/policy/write logic lives outside the GUI
  (`csvdyn/controller.py`, `policy.py`, `transform.py`,
  `output_writer.py`); `csvdyn/gui.py` only renders the results. This
  controller/presenter split means an upload step can be added as a new
  stage after `release_output()` without touching the GUI layer.

When upload is added, the threat model changes substantially and will
need its own review: network egress becomes possible (so A2 no longer
holds), the destination's access control and transport security become
part of the trust boundary, and the question of whether to add a
server-side pepper/key (reversing part of A4) should be revisited at that
point. None of that is decided or implemented here.

**Update: Phase 2 now exists, outside this repository.** Staff upload
csvdyn's output (the `.processed.csv` + `.manifest.json` pair) through
the web page [kmch-admin](https://github.com/Panoppar/kmch-admin)
(per-user sign-in, audit log), which re-checks every pair and lands it
in the [kmch-bi](https://github.com/Panoppar/kmch-bi) warehouse, where
the pipeline checks it again before loading. Neither runs on an end
user's machine, and neither changes anything about Phase 1: csvdyn
itself still has no upload code and never opens a network connection.
The earlier in-repo prototype (`data_platform/`, with a shared-secret
upload page) was removed; it is kept at the tag `data-platform-final`.
