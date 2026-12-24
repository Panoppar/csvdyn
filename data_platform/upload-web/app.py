"""Small upload web app: a hospital staff member who already ran csvdyn
on their own machine (Phase 1 -- see ../../SECURITY.md) picks the
resulting *.processed.csv + *.manifest.json pair, and this app pushes
them to SeaweedFS for the bronze/silver/gold pipeline to pick up.

This app does NOT trust that the files it receives are actually what
they claim to be. Before anything is written to SeaweedFS, it
re-validates every uploaded CSV against the SAME rule definitions and
policy logic csvdyn itself uses (imported directly from the csvdyn
package -- see the docker-compose volume mount), independently of
whatever csvdyn instance produced the file:

  1. filenames pair up as <stem>.processed.csv + <stem>.manifest.json
  2. the manifest parses as JSON and names a rule that actually exists
  3. the uploaded CSV's recomputed sha256 matches the manifest's
     output_sha256 (catches corruption or tampering in transit)
  4. the CSV's header is EXACTLY that rule's expected output columns
     (no more, no fewer)
  5. every column the rule requires to be hashed is, in every row,
     either empty or a plausible hex digest for its hash mode

Only if all of that passes does the pair get uploaded. This is a
second, independent check -- it does not replace csvdyn's own policy
gate, which already ran locally before this file ever existed.

Authentication here is a placeholder: a single shared secret, checked
with a constant-time comparison. This is NOT sufficient access control
for a real deployment -- see ../README.md "What this prototype does not
solve" for what a real deployment needs instead (per-user auth via the
hospital's own SSO/AD, audit logging of who uploaded what, TLS).
"""

from __future__ import annotations

import hashlib
import hmac
import io
import json
import os
import re
import sys
from pathlib import Path

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError
from fastapi import FastAPI, Form, Request, UploadFile
from fastapi.responses import HTMLResponse
from fastapi.templating import Jinja2Templates

sys.path.insert(0, "/app")  # ../csvdyn and ../config are mounted here (see docker-compose.yml)

from csvdyn.config import load_ruleset  # noqa: E402
from csvdyn.hashing import SHA256_HEX_LEN, is_valid_hex_string_or_empty  # noqa: E402

APP_DIR = Path(__file__).resolve().parent
RULESET = load_ruleset(Path("/app/config/rules.yaml"))
UPLOAD_SHARED_SECRET = os.environ["UPLOAD_SHARED_SECRET"]
BUCKET = os.environ["UPLOAD_BUCKET"]

app = FastAPI(title="csvdyn upload")
templates = Jinja2Templates(directory=str(APP_DIR / "templates"))

_FILENAME_RE = re.compile(r"^(?P<stem>.+)\.(processed\.csv|manifest\.json)$")
_REPORT_MONTH_RE = re.compile(r"^\d{4}-(0[1-9]|1[0-2])$")


def make_s3_client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ["SEAWEEDFS_S3_ENDPOINT"],
        aws_access_key_id=os.environ["SEAWEEDFS_UPLOAD_ACCESS_KEY"],
        aws_secret_access_key=os.environ["SEAWEEDFS_UPLOAD_SECRET_KEY"],
        config=BotoConfig(signature_version="s3v4"),
        region_name="us-east-1",
    )


def ensure_bucket(s3) -> None:
    try:
        s3.head_bucket(Bucket=BUCKET)
    except ClientError:
        s3.create_bucket(Bucket=BUCKET)


def check_token(token: str) -> bool:
    return hmac.compare_digest(token.strip(), UPLOAD_SHARED_SECRET)


def validate_pair(csv_bytes: bytes, manifest_bytes: bytes) -> tuple[bool, str, str | None]:
    """Returns (ok, message_th, rule_name)."""
    try:
        manifest = json.loads(manifest_bytes.decode("utf-8"))
    except json.JSONDecodeError:
        return False, "ไฟล์ manifest.json ไม่ถูกต้อง", None

    rule_name = manifest.get("rule")
    rule = next((r for r in RULESET.rules if r.name == rule_name), None)
    if rule is None:
        return False, f"ไม่รู้จักรูปแบบไฟล์ '{rule_name}' ใน manifest", None

    expected_sha256 = manifest.get("output_sha256")
    actual_sha256 = hashlib.sha256(csv_bytes).hexdigest()
    if expected_sha256 != actual_sha256:
        return False, "ค่า sha256 ของไฟล์ CSV ไม่ตรงกับที่ระบุใน manifest (ไฟล์อาจถูกแก้ไขหรือเสียหาย)", rule_name

    import csv as csv_module

    reader = csv_module.DictReader(io.StringIO(csv_bytes.decode("utf-8")))
    header = reader.fieldnames or []
    expected_columns = rule.output_columns()
    if set(header) != set(expected_columns):
        return False, "คอลัมน์ในไฟล์ CSV ไม่ตรงกับรูปแบบที่คาดไว้", rule_name

    argon2_hex_len = RULESET.argon2.hash_len * 2
    for row in reader:
        for col_name in rule.must_hash:
            value = row.get(col_name, "")
            mode = rule.mode_for_target(col_name)
            expected_hex_len = SHA256_HEX_LEN if mode == "sha256" else argon2_hex_len
            if not is_valid_hex_string_or_empty(value, expected_hex_len):
                return False, f"พบข้อมูลที่ยังไม่ถูกเข้ารหัสในคอลัมน์ '{col_name}' จึงปฏิเสธไฟล์นี้", rule_name

    return True, "ผ่านการตรวจสอบ", rule_name


@app.get("/", response_class=HTMLResponse)
def index(request: Request):
    return templates.TemplateResponse(request, "index.html", {"results": None})


@app.post("/upload", response_class=HTMLResponse)
async def upload(
    request: Request,
    token: str = Form(...),
    month: str = Form(""),
    files: list[UploadFile] = None,
):
    if not check_token(token):
        return templates.TemplateResponse(
            request, "index.html", {"results": [{"filename": "-", "ok": False, "message": "รหัสผ่านไม่ถูกต้อง"}]}
        )

    month = month.strip()
    month_valid = bool(_REPORT_MONTH_RE.match(month))

    files = files or []
    by_stem: dict[str, dict[str, bytes]] = {}
    for f in files:
        m = _FILENAME_RE.match(f.filename or "")
        if not m:
            continue
        stem = m.group("stem")
        kind = "csv" if f.filename.endswith(".processed.csv") else "manifest"
        by_stem.setdefault(stem, {})[kind] = await f.read()

    results = []
    s3 = make_s3_client()
    ensure_bucket(s3)

    for stem, parts in by_stem.items():
        if "csv" not in parts or "manifest" not in parts:
            results.append({"filename": stem, "ok": False, "message": "ต้องอัปโหลดไฟล์ .processed.csv คู่กับ .manifest.json เสมอ"})
            continue

        ok, message, rule_name = validate_pair(parts["csv"], parts["manifest"])
        if not ok:
            results.append({"filename": stem, "ok": False, "message": message})
            continue

        rule = next((r for r in RULESET.rules if r.name == rule_name), None)
        manifest_bytes = parts["manifest"]
        if rule is not None and rule.requires_report_month:
            if not month_valid:
                results.append(
                    {
                        "filename": stem,
                        "ok": False,
                        "message": f"ไฟล์รูปแบบ '{rule_name}' ต้องระบุเดือนของรายงาน (เช่น 2026-11) ก่อนอัปโหลด",
                    }
                )
                continue
            # requires_report_month files have no date column of their own
            # (see rules.yaml) -- the month picked in the form above is
            # written into the manifest here, before storage. This does
            # NOT invalidate the manifest's own output_sha256 check
            # (validate_pair already ran, above): that hash only ever
            # covered the CSV bytes, never the manifest's own content.
            manifest_obj = json.loads(manifest_bytes.decode("utf-8"))
            manifest_obj["report_month"] = month
            manifest_bytes = json.dumps(manifest_obj).encode("utf-8")

        prefix = f"incoming/{rule_name}"
        s3.put_object(Bucket=BUCKET, Key=f"{prefix}/{stem}.processed.csv", Body=parts["csv"])
        s3.put_object(Bucket=BUCKET, Key=f"{prefix}/{stem}.manifest.json", Body=manifest_bytes)
        results.append({"filename": stem, "ok": True, "message": f"อัปโหลดสำเร็จ (รูปแบบ: {rule_name})"})

    return templates.TemplateResponse(request, "index.html", {"results": results})


@app.get("/healthz")
def healthz():
    return {"status": "ok", "rules_loaded": len(RULESET.rules)}
