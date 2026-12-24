"""One-off helper: runs csvdyn locally against the 24 mock
revenuebypayor{opd,ipd}_YYYY-MM.csv files, then uploads each result
through the real upload-web endpoint -- same two-step flow as
process_and_upload_batch.py, except these files require a "month" form
field (upload-web has no filename-based month parsing; see rules.yaml's
requires_report_month comment) since the real hospital export has no
date column of its own. The month is parsed out of each mock file's own
name here only because that's the one place in this whole flow that's
allowed to stand in for a human picking it from upload-web's month
field -- the pipeline itself never reads it from the filename.
"""

import re
import sys
import tempfile
from pathlib import Path

import requests

from _env_guard import require_dev_environment

require_dev_environment("process_and_upload_revenue.py")

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from csvdyn.config import load_ruleset  # noqa: E402
from csvdyn.controller import process_file  # noqa: E402

MOCK_DIR = Path(__file__).resolve().parent
FILENAME_RE = re.compile(r"^(revenuebypayor(?:opd|ipd))_(\d{4}-\d{2})\.csv$")

TOKEN = "devsecrettoken"
UPLOAD_URL = "http://localhost:8080/upload"

rs = load_ruleset()

files = sorted(p.name for p in MOCK_DIR.glob("revenuebypayor*.csv"))
print(f"found {len(files)} revenue files")

with tempfile.TemporaryDirectory() as tmp:
    out_dir = Path(tmp)
    for filename in files:
        m = FILENAME_RE.match(filename)
        if not m:
            print(f"skipping {filename}: doesn't match expected naming")
            continue
        month = m.group(2)

        src = MOCK_DIR / filename
        print(f"processing {filename} (month={month}) ...", flush=True)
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
                data={"token": TOKEN, "month": month},
                files=[
                    ("files", (csv_path.name, f_csv, "text/csv")),
                    ("files", (manifest_path.name, f_manifest, "application/json")),
                ],
            )
        ok = "result ok" in resp.text or ("ok" in resp.text and "อัปโหลดสำเร็จ" in resp.text)
        print(f"  uploaded: {'OK' if ok else 'CHECK RESPONSE'}")
        if not ok:
            print(f"  response snippet: {resp.text[:500]}")

print("done")
