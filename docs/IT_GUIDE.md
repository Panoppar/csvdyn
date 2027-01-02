# IT_GUIDE.md -- deploying csvdyn (Phase 1)

Audience: hospital IT staff installing and supporting csvdyn on
end-user Windows machines.

## What this program does and does not do

csvdyn converts a CSV export (currently: appointment lists) into a
de-identified-looking CSV plus a metadata manifest, entirely on the
user's own machine. **It never connects to any network.** It does not
upload anything: staff upload its output files themselves through the
separate web page kmch-admin (see README, "Where the output goes").

**Important:** the output is hashed but NOT truly anonymous (see
SECURITY.md). Output files must be handled as personal data under your
hospital's existing policies -- same access controls, same retention
rules as the original data would require.

## Installation (per-user, no admin rights needed)

1. Copy the built folder (see "Building" below) to the user's machine,
   e.g. `C:\Users\<user>\AppData\Local\Programs\csvdyn\`.
2. No installer, registry changes, or admin rights are required. The
   folder is self-contained (PyInstaller one-folder build).
3. Optionally create a desktop/Start Menu shortcut to
   `csvdyn\csvdyn.exe` for the user.

There is no silent background service, scheduled task, or auto-update.
Updating csvdyn means replacing the folder with a new build.

## Where files live

| What | Default location | Configurable? |
|---|---|---|
| Output CSVs + manifests | `%USERPROFILE%\Documents\csvdyn_output\` | Yes, via `settings.json` next to the executable -- **not** from the app's own UI, so end users cannot redirect output without IT's involvement. |
| Rejected-rows reports | same output folder, `*.rejects.csv` | same as above |
| Conversion history (dedupe warning) | `%LOCALAPPDATA%\csvdyn\history.json` | No |
| Logs | `%LOCALAPPDATA%\csvdyn\logs\csvdyn.log` (rotates at 2 MB, 3 backups) | No |
| Rule definitions (read-only) | `<install folder>\config\rules.yaml` | IT-managed only; no in-app editor |

## Folder permissions (important)

Because output files are still personal data (see SECURITY.md A4), the
output folder should get the same access restrictions your hospital
already applies to the source CSV exports:

- Limit `csvdyn_output` to the user who produced it (and whatever
  support/audit accounts your policy requires) -- it defaults to the
  user's own `Documents` folder, which is already private by default on
  a standard per-user Windows profile, but verify this on your fleet's
  specific configuration (shared/kiosk profiles, folder redirection to a
  network share, etc.).
- If `Documents` is redirected to a network share in your environment,
  confirm that share's ACLs and encryption-at-rest meet the same bar as
  for the original source data.
- Treat `history.json` and the log folder the same way; they contain
  sha256 hashes and (optionally) filenames, not raw values, but should
  still not be world-readable.

## Diagnosing a user-reported error

The GUI shows a short Thai message plus a code like `E-POL-03`. Codes:

| Code | Meaning |
|---|---|
| `E-POL-01` | File's header didn't match any known rule -- wrong file type, or header was edited/exported differently than expected. |
| `E-POL-02` | The matched rule doesn't hash every required column -- a config problem, not a data problem. Check `config/rules.yaml`. |
| `E-POL-03` | A required column still has plaintext in it after transform -- likely a bug; escalate to development, do not patch around it. |
| `E-POL-04` | Too many rows were rejected (over `policy.max_reject_ratio`, default 5%) -- usually a malformed source file (bad dates, missing columns). |
| `E-POL-05` | Output would contain a column the rule didn't expect -- a config/rule mismatch. |
| `E-IO-01` | File couldn't be read (permissions, in-use, not actually a CSV). |
| `E-IO-02` | Couldn't write to the output folder (permissions, disk full, path too long). |

Individual rows (not the whole file) can also be rejected and listed in
that run's `*.rejects.csv`, with their own reason codes (no cell values,
just row number / column / code):

| Code | Meaning |
|---|---|
| `E-ROW-COL` | The row doesn't have a value for a column the rule expects. |
| `E-ROW-DATE` | A date column's value didn't match any of the accepted date formats. |
| `E-ROW-AGE` | An age column's value isn't a valid non-negative whole number. |
| `E-ROW-AGESEX` | A combined "Age/Sex" value wasn't in the expected `age/sex` format (e.g. `45/M`). |

A single file with too many row-level rejects fails the whole file with
`E-POL-04` (over the 5% reject-ratio threshold) rather than silently
dropping most of its rows.

Full technical detail for any of these is in
`%LOCALAPPDATA%\csvdyn\logs\csvdyn.log` -- it never contains cell values
or patient names, so it's safe to attach to a support ticket, but may
contain filenames if `log_filenames` was turned on in `settings.json`.

## Building from source

See [`build_windows.ps1`](../build_windows.ps1) in the project root. Run
it on a Windows machine (or a Windows GitHub Actions runner) with Python
3.11+ installed. It:

1. Creates a virtualenv and installs `requirements.lock`.
2. Runs PyInstaller in one-folder mode.
3. Copies `config/` next to the built executable.

### CI (GitHub Actions) notes

Use a `windows-latest` runner. Cache the venv/pip directory by hashing
`requirements.lock` to speed up repeat builds. Run `pytest` before
packaging so a broken build never gets shipped. Artifact: the whole
`dist/csvdyn/` folder, zipped.

### Code signing

PyInstaller executables are frequently flagged by antivirus/SmartScreen
because they are unsigned. **Recommendation: sign `csvdyn.exe` with your
organization's code-signing certificate** (e.g. via `signtool.exe` in CI
after the PyInstaller build step) before distributing it widely --
this significantly reduces false-positive AV blocks and SmartScreen
warnings for end users running as a standard, non-admin account.
