"""Pipeline service: polls SeaweedFS for newly uploaded de-identified
files, lands them in bronze (1:1, untyped, append-only), then rebuilds
silver (typed/cleaned) and gold (dashboard-ready) from bronze/silver.

This is a simple poll-and-rebuild design, not an incremental streaming
pipeline: on any new file, silver and gold are fully recomputed from
bronze/silver via TRUNCATE + INSERT SELECT. That is correct-by-
construction and fast enough at this project's data volume (tens of
thousands of rows); a larger deployment would want incremental
merge/upsert logic instead of a full rebuild every cycle.
"""

from __future__ import annotations

import csv
import io
import json
import os
import sys
import time
from pathlib import Path

import boto3
from botocore.config import Config as BotoConfig
from botocore.exceptions import ClientError

sys.path.insert(0, "/app")  # ../csvdyn and ../config are mounted here (see docker-compose.yml)

from csvdyn.config import load_ruleset  # noqa: E402

import db  # noqa: E402
from bronze_schema import bronze_table_name, generate_bronze_ddl  # noqa: E402

POLL_INTERVAL_SECONDS = int(os.environ.get("POLL_INTERVAL_SECONDS", "20"))
BUCKET = os.environ["UPLOAD_BUCKET"]
INCOMING_PREFIX = "incoming/"

SQL_DIR = Path(__file__).resolve().parent / "sql"
RULES_PATH = Path("/app/config/rules.yaml")


def log(msg: str) -> None:
    print(f"[pipeline] {msg}", flush=True)


def make_s3_client():
    return boto3.client(
        "s3",
        endpoint_url=os.environ["SEAWEEDFS_S3_ENDPOINT"],
        aws_access_key_id=os.environ["SEAWEEDFS_PIPELINE_ACCESS_KEY"],
        aws_secret_access_key=os.environ["SEAWEEDFS_PIPELINE_SECRET_KEY"],
        config=BotoConfig(signature_version="s3v4"),
        region_name="us-east-1",
    )


def ensure_bucket(s3) -> None:
    try:
        s3.head_bucket(Bucket=BUCKET)
    except ClientError:
        log(f"creating bucket {BUCKET!r}")
        s3.create_bucket(Bucket=BUCKET)


def ensure_bronze_schema(ruleset) -> None:
    conn = db.connect()
    try:
        db.run_statements(conn, generate_bronze_ddl(ruleset))
    finally:
        conn.close()
    log("bronze schema ensured")


def already_ingested(output_sha256: str) -> bool:
    conn = db.connect("bronze")
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT 1 FROM ingestion_log WHERE output_sha256=%s", (output_sha256,))
            return cur.fetchone() is not None
    finally:
        conn.close()


def list_manifest_keys(s3) -> list[str]:
    keys = []
    paginator = s3.get_paginator("list_objects_v2")
    for page in paginator.paginate(Bucket=BUCKET, Prefix=INCOMING_PREFIX):
        for obj in page.get("Contents", []):
            if obj["Key"].endswith(".manifest.json"):
                keys.append(obj["Key"])
    return keys


def ingest_one(s3, ruleset, manifest_key: str) -> None:
    csv_key = manifest_key[: -len(".manifest.json")] + ".processed.csv"

    manifest_bytes = s3.get_object(Bucket=BUCKET, Key=manifest_key)["Body"].read()
    manifest = json.loads(manifest_bytes.decode("utf-8"))

    output_sha256 = manifest["output_sha256"]
    rule_name = manifest["rule"]

    if already_ingested(output_sha256):
        log(f"skip (already ingested): {manifest_key}")
        return

    rule = next((r for r in ruleset.rules if r.name == rule_name), None)
    if rule is None:
        log(f"REJECT {manifest_key}: unknown rule {rule_name!r} in manifest")
        return

    try:
        csv_bytes = s3.get_object(Bucket=BUCKET, Key=csv_key)["Body"].read()
    except ClientError:
        log(f"skip (no matching csv yet): {manifest_key}")
        return

    reader = csv.DictReader(io.StringIO(csv_bytes.decode("utf-8")))
    header = reader.fieldnames or []
    expected = rule.output_columns()
    if set(header) != set(expected):
        log(f"REJECT {csv_key}: header {header} does not match rule {rule_name}'s expected columns {expected}")
        return
    rows = list(reader)

    conn = db.connect("bronze")
    try:
        table = bronze_table_name(rule.name).split(".", 1)[1]  # bronze.`name` -> `name`
        col_list = ", ".join(f"`{c}`" for c in expected)
        meta_cols = (
            "_object_key, _source_filename, _source_sha256, _output_sha256, _config_version, "
            "_hash_scheme_version, _program_version, _rows_in, _rows_out, _rows_rejected, "
            "_manifest_timestamp, _row_num, _report_month"
        )
        placeholders = ", ".join(["%s"] * len(expected))
        meta_placeholders = ", ".join(["%s"] * 13)
        insert_sql = (
            f"INSERT IGNORE INTO {table} ({col_list}, {meta_cols}) VALUES ({placeholders}, {meta_placeholders})"
        )

        # "2026-11" (as picked in the upload-web month field) -> "2026-11-01";
        # absent for every rule that doesn't set requires_report_month.
        report_month_raw = manifest.get("report_month")
        report_month = f"{report_month_raw}-01" if report_month_raw else None

        values = []
        for i, row in enumerate(rows, start=1):
            row_values = [row.get(c, "") for c in expected]
            meta_values = [
                csv_key,
                manifest.get("source_filename", ""),
                manifest.get("source_sha256", ""),
                output_sha256,
                manifest.get("config_version", ""),
                manifest.get("hash_scheme_version", ""),
                manifest.get("program_version", ""),
                manifest.get("rows_in", 0),
                manifest.get("rows_out", 0),
                manifest.get("rows_rejected", 0),
                manifest.get("timestamp", ""),
                i,
                report_month,
            ]
            values.append(row_values + meta_values)

        with conn.cursor() as cur:
            cur.executemany(insert_sql, values)
            cur.execute(
                "INSERT INTO ingestion_log "
                "(object_key, rule_name, source_filename, source_sha256, output_sha256, rows_in, rows_out, rows_rejected) "
                "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
                (
                    csv_key, rule.name, manifest.get("source_filename", ""), manifest.get("source_sha256", ""),
                    output_sha256, manifest.get("rows_in", 0), manifest.get("rows_out", 0), manifest.get("rows_rejected", 0),
                ),
            )
    finally:
        conn.close()

    log(f"ingested {csv_key}: {len(rows)} rows -> bronze.{rule.name}")


def rebuild_layer(sql_subdir: str) -> None:
    directory = SQL_DIR / sql_subdir
    if not directory.exists():
        return
    conn = db.connect()
    try:
        for path in sorted(directory.glob("*.sql")):
            log(f"running {sql_subdir}/{path.name}")
            db.run_sql_file(conn, str(path))
    finally:
        conn.close()


def poll_once(s3, ruleset) -> int:
    manifest_keys = list_manifest_keys(s3)
    processed = 0
    for key in manifest_keys:
        before = already_ingested_count()
        ingest_one(s3, ruleset, key)
        after = already_ingested_count()
        if after > before:
            processed += 1
    return processed


def already_ingested_count() -> int:
    conn = db.connect("bronze")
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) AS n FROM ingestion_log")
            return cur.fetchone()["n"]
    finally:
        conn.close()


def main() -> None:
    ruleset = load_ruleset(RULES_PATH)
    log(f"loaded {len(ruleset.rules)} rules from {RULES_PATH}")

    s3 = make_s3_client()
    ensure_bucket(s3)
    ensure_bronze_schema(ruleset)

    # Always rebuild on startup, not only after a newly-ingested file:
    # if a previous rebuild failed partway through (bad data, a SQL bug),
    # silver/gold are left stale until something happens to trigger
    # another rebuild. A fresh container start is exactly the moment an
    # operator expects the warehouse to catch back up.
    log("rebuilding silver and gold on startup")
    try:
        rebuild_layer("silver")
        rebuild_layer("gold")
        log("startup rebuild complete")
    except Exception as exc:  # noqa: BLE001 -- don't let a bad rebuild block the poll loop from starting
        log(f"ERROR during startup rebuild: {exc!r}")

    log("entering poll loop")
    while True:
        try:
            processed = poll_once(s3, ruleset)
            if processed > 0:
                log(f"{processed} new file(s) ingested -- rebuilding silver and gold")
                rebuild_layer("silver")
                rebuild_layer("gold")
                log("rebuild complete")
        except Exception as exc:  # noqa: BLE001 -- keep the poll loop alive across transient errors
            log(f"ERROR during poll cycle: {exc!r}")
        time.sleep(POLL_INTERVAL_SECONDS)


if __name__ == "__main__":
    main()
