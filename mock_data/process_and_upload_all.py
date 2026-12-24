"""One-off helper: runs csvdyn locally against every mock_data file, then
uploads each result through the real upload-web endpoint -- exactly the
two-step flow a hospital staff member would do by hand. Used here to
refill the stack with mock data after a -Fresh reset.
"""

import sys
import tempfile
from pathlib import Path

import requests

from _env_guard import require_dev_environment

require_dev_environment("process_and_upload_all.py")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from csvdyn.config import load_ruleset  # noqa: E402
from csvdyn.controller import process_file  # noqa: E402

# revenuebypayor{opd,ipd}_*.csv need a "month" form field upload-web now
# requires for them (see rules.yaml's requires_report_month) -- this
# script doesn't send one, so they'd just be correctly rejected; use
# process_and_upload_revenue.py for those instead.
FILES = sorted(
    p.name for p in (ROOT / "mock_data").glob("*.csv")
    if not p.name.startswith("revenuebypayor")
)

TOKEN = "devsecrettoken"
UPLOAD_URL = "http://localhost:8080/upload"

rs = load_ruleset()

with tempfile.TemporaryDirectory() as tmp:
    out_dir = Path(tmp)
    for filename in FILES:
        src = ROOT / "mock_data" / filename
        print(f"processing {filename} ...", flush=True)
        outcome = process_file(src, rs, output_dir=out_dir)
        if not outcome.success:
            print(f"  FAILED: {outcome.error_code} {outcome.error_message_th}")
            continue
        print(f"  rows: {outcome.rows_in} in / {outcome.rows_out} out / {outcome.rows_rejected} rejected")

        csv_path = outcome.released.processed_csv_path
        manifest_path = outcome.released.manifest_json_path
        with open(csv_path, "rb") as f_csv, open(manifest_path, "rb") as f_manifest:
            resp = requests.post(
                UPLOAD_URL,
                data={"token": TOKEN},
                files=[
                    ("files", (csv_path.name, f_csv, "text/csv")),
                    ("files", (manifest_path.name, f_manifest, "application/json")),
                ],
            )
        ok = "result ok" in resp.text
        if ok:
            print("  uploaded: OK")
        else:
            # The response can carry Thai text (upload-web's rejection
            # messages); some Windows consoles can't encode that in
            # their active codepage and raise on a plain print, which
            # used to silently abort the rest of this loop.
            safe = resp.text[:200].encode(sys.stdout.encoding or "utf-8", errors="replace").decode(
                sys.stdout.encoding or "utf-8", errors="replace"
            )
            print(f"  uploaded: CHECK RESPONSE: {safe}")

print("done")
