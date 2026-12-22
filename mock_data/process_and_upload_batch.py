"""One-off helper: runs csvdyn locally against a batch of mock_data
files, then uploads each result through the real upload-web endpoint --
exactly the two-step flow a hospital staff member would do by hand.
Used here to populate more of the gold tables with real data for the
Metabase dashboards, skipping the handful of very large files (tens of
thousands of Argon2id hashes, correctly slow by design) for turnaround
time.
"""

import sys
import tempfile
from pathlib import Path

import requests

from _env_guard import require_dev_environment

require_dev_environment("process_and_upload_batch.py")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from csvdyn.config import load_ruleset  # noqa: E402
from csvdyn.controller import process_file  # noqa: E402

FILES = [
    "outpatientstatistics.csv",
    "patientonwards.csv",
    "drugdispense_by_benefits.csv",
]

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
        print(f"  uploaded: {'OK' if ok else 'CHECK RESPONSE'}")

print("done")
