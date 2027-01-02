# csvdyn

<!-- kmch-stack:start -->
> Part of the **KMCH stack**. How the repos fit together: [stack overview](https://github.com/Panoppar/kmch-bi/blob/main/docs/stack.md). Related repos are listed at the end of this page.
<!-- kmch-stack:end -->

A local-only desktop tool that reads a hospital CSV export, cuts/formats
columns, and hashes personal-data columns with Argon2id, per the rules in
`config/rules.yaml` (17 report types). **It has no network access and no
upload step**: staff upload its output with the separate web app
[kmch-admin](https://github.com/Panoppar/kmch-admin), which lands it in the
kmch-bi warehouse. See [SECURITY.md](SECURITY.md) for the full threat model and
[docs/IT_GUIDE.md](docs/IT_GUIDE.md) / [docs/USER_GUIDE_TH.md](docs/USER_GUIDE_TH.md)
for deployment and end-user instructions.

## Project layout

```
csvdyn/
  config.py          # loads config/rules.yaml (read-only)
  hashing.py          # Argon2id, deterministic salt, NO pepper/secret
  transform.py         # applies a matched rule's column actions
  policy.py            # the pre-release policy gate (section "Policy gate" in SECURITY.md)
  output_writer.py     # atomic, collision-safe writes; CSV/manifest/rejects
  release.py           # release_output() -- the single chokepoint before files are written
  history.py           # local JSON "already converted this file" tracker
  logging_setup.py     # value-free, rotating logging
  controller.py         # orchestrates the full pipeline (no UI code)
  gui.py                # Tkinter presenter -- renders controller results only
config/
  rules.yaml           # column rules + policy thresholds (read-only at runtime)
sample_data/
  appointmentlist.csv  # small fixed fixture -- several tests assert its exact contents
tests/                 # unit + required security tests
docs/
  IT_GUIDE.md
  USER_GUIDE_TH.md
build_windows.ps1       # PyInstaller one-folder packaging script
requirements.lock       # pinned runtime dependencies
requirements-dev.lock    # pinned dev/test/build tooling
```

## Setting up a dev environment

```powershell
python -m venv .venv
.\.venv\Scripts\pip install -r requirements.lock -r requirements-dev.lock
```

## Running the tests

```powershell
.\.venv\Scripts\python -m pytest tests/ -v
```

The tests include the required security tests from spec section 6:
no-plaintext-leak, policy-blocks-all-output-on-failure, no-cell-values-in-logs,
no-network-connection-ever, and no-pepper/keyring-code-anywhere.

## Running the GUI locally

```powershell
.\.venv\Scripts\python -m csvdyn.gui
```

## Building the Windows package

See [build_windows.ps1](build_windows.ps1) and
[docs/IT_GUIDE.md](docs/IT_GUIDE.md).

## Keeping mock data out of production

`mock_data/`'s scripts generate fictional hospital data -- useful for
local dev/demos, but it must never reach a machine holding real patient
data. Two layers enforce this:

- The `ENVIRONMENT` setting in this repository's `.env` (copy
  `.env.example`; gitignored): `generate_mock_data.py` hard-refuses to
  run at all when it's `production` (see `mock_data/_env_guard.py`).
- [package_for_production.ps1](package_for_production.ps1): builds a
  deployable archive via `git archive` with `mock_data/` excluded
  entirely, not just blocked at runtime. Use this (not a manual
  copy/zip) when packaging this repo for a production machine.

## Where the output goes

csvdyn stops at files on the user's own disk. Staff upload each
`.processed.csv` + `.manifest.json` pair through the web page
[kmch-admin](https://github.com/Panoppar/kmch-admin), which lands it in
the [kmch-bi](https://github.com/Panoppar/kmch-bi) data warehouse
(pipeline and Metabase dashboards). `config/rules.yaml` here is the one
source of truth for both: kmch-admin and kmch-bi read it to recognise
and re-check each report. The old in-repo web platform (`data_platform/`)
was removed; it is kept at the tag `data-platform-final`.

## Design notes worth knowing before touching the code

- **No pepper, anywhere, on purpose.** See SECURITY.md A4. Do not add one
  back without updating `tests/test_security_no_pepper.py` and rereading
  that section.
- **The policy gate in `policy.py` is independent of what a rule
  declares.** Even if a rule's YAML says a column is hashed, the gate
  re-checks the actual output cells for the hash pattern before any file
  is written. Don't remove that re-check as "redundant" -- it is the
  thing that catches a transform bug before it becomes a data leak.
- **`release_output()` is the only path from "approved data" to "bytes on
  disk that staff can upload."** Anything that consumes the output must
  start from its `ReleasedOutput` return value -- never a raw path. Upload
  itself lives in kmch-admin, not here.
- **No new dependency that talks to a network**, ever. If a future
  dependency transitively pulls one in, that's a problem to flag, not
  silence.

## Branches: main is production, dev has the mock data

- `main` is deployment-ready: the desktop app, its rules, its tests and the
  small fixed test fixture in `sample_data/` (the tests need it; it is never
  packaged). CI runs every test on Windows, GUI test included.
- `dev` is `main` plus `mock_data/`: the generator for realistic
  multi-month mock exports of all 17 report types, its output, and the
  `.env` guard that refuses to run it when `ENVIRONMENT=production`. Use it
  for demos and dashboard testing (see `dev/README.md` there).
- Work goes to `main` (feature branch → pull request); `main` is merged into
  `dev`, never the other way. CI fails if `mock_data/` reaches `main`.

<!-- kmch-stack-repos:start -->
## Related repositories

Part of the KMCH stack; see the [stack overview](https://github.com/Panoppar/kmch-bi/blob/main/docs/stack.md) for how they fit together, ports and the order to start them in.

| Repo | What |
|---|---|
| [kmch-screening-frontend](https://github.com/Panoppar/kmch-screening-frontend) | Patient screening app (LINE LIFF) and satisfaction survey |
| [kmch-screening-backend](https://github.com/Panoppar/kmch-screening-backend) | Screening API |
| [kmch-screening-db](https://github.com/Panoppar/kmch-screening-db) | Screening database migrations (golang-migrate) |
| [kmch-screening-engine](https://github.com/Panoppar/kmch-screening-engine) | Shared scoring engine and types for the app and the API |
| [csvdyn](https://github.com/Panoppar/csvdyn) (this repo) | Desktop app that de-identifies hospital CSV exports on the staff PC |
| [kmch-admin](https://github.com/Panoppar/kmch-admin) | Staff upload page: lands csvdyn output in the warehouse |
| [kmch-bi](https://github.com/Panoppar/kmch-bi) | Data warehouse (bronze/silver/gold), pipeline and Metabase dashboards |
| [ML](https://github.com/Panoppar/ML) | Area clustering and priority models on the warehouse |
| [VM_Hardening](https://github.com/Panoppar/VM_Hardening) (private) | Front door (Caddy + Coraza WAF, HTTPS), monitoring and server hardening |
<!-- kmch-stack-repos:end -->
