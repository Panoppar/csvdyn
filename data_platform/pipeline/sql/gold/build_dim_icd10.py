"""Builds 19_dim_icd10.sql (a full ICD-10 code + description reference
table) from CMS's official, freely-downloadable ICD-10-CM order file.

Run: python build_dim_icd10.py
(from this directory, or anywhere -- paths below are relative to this
script's own location, not the caller's cwd)

Source and reproducibility
---------------------------
There is no single free, no-registration download of WHO's own
international ICD-10 code list (the WHO ICD-API requires OAuth client
registration). CMS's ICD-10-CM (the US "Clinical Modification") is the
most complete freely-downloadable alternative: for essentially every
code this project's mock data and surveillance tables use (3-character
categories up through 7-character billable codes), ICD-10-CM's text and
code are the same as WHO ICD-10's -- the CM-specific additions are
almost entirely extra specificity (laterality, encounter type, etc.) at
the 5th-7th character, not divergence at the codes this project cares
about. The one confirmed gap: U04.9 (SARS, a WHO-only code from the
2003 outbreak era) does not exist in the current ICD-10-CM release --
ICD-10-CM never carried it. That is a real, documented limitation of
this source, not a bug in this script.

SOURCE_URL below is pinned to the FY2027 release (effective
2026-10-01, current as of when this script was written in December
2026). CMS publishes a new "Code Descriptions in Tabular Order" ZIP
every fiscal year at
https://www.cms.gov/medicare/coding-billing/icd-10-codes -- to refresh
this table for a later year, update SOURCE_URL to that year's ZIP link
from that page, delete EXPECTED_SHA256 (or update it to the new ZIP's
hash, printed by this script on a hash mismatch), and rerun. Every run
re-derives 19_dim_icd10.sql byte-for-byte from the same cached ZIP --
nothing here is hand-edited.

SOURCE_URL is checked against EXPECTED_SHA256 before parsing so a
future run silently picking up a changed file (whether CMS revises the
ZIP in place, or a network issue serves something else) is caught
loudly rather than silently producing different data than last time.
"""
import hashlib
import io
import pathlib
import urllib.request
import zipfile

SOURCE_URL = "https://www.cms.gov/files/zip/2027-code-descriptions-tabular-order.zip"
EXPECTED_SHA256 = "91c6c9d1117764ce72375a0f3a5493b1725dafbc1ab283b55799076c9e194965"
ZIP_MEMBER = "Code Descriptions/icd10cm_order_2027.txt"

HERE = pathlib.Path(__file__).resolve().parent
CACHE_DIR = HERE / ".cache"
CACHE_ZIP = CACHE_DIR / "icd10cm_2027.zip"
OUTPUT_SQL = HERE / "19_dim_icd10.sql"

# Fixed-width layout of CMS's "order" file (documented by CMS's own
# icd10OrderFiles.pdf, confirmed against this exact 2027 file):
#   cols  0- 4  (5 chars): order number, unused here
#   col      5  : space
#   cols  6-12  (7 chars): code, left-justified, no decimal point
#   col     13  : space
#   col     14  : billable flag ('0' = category/header, '1' = billable leaf)
#   col     15  : space
#   cols 16-75  (60 chars): short description, unused here (long is a superset)
#   col     76  : space
#   cols 77+    : long description (to end of line)
ORDER_NUMBER = slice(0, 5)
CODE = slice(6, 13)
BILLABLE = 14
LONG_DESC = slice(77, None)


def dotted(code: str) -> str:
    """CMS order-file codes have no decimal point (e.g. "A000"). This
    project's own tables (gold.disease_506_icd10_map,
    gold.dangerous_disease_icd10_map, the mock-data ICD10 catalogs) all
    use the standard single-decimal billing format (e.g. "A20.1",
    "S06.0X0A") -- one dot after the 3-character category, nothing
    else."""
    return code if len(code) <= 3 else code[:3] + "." + code[3:]


def fetch_zip_bytes() -> bytes:
    CACHE_DIR.mkdir(exist_ok=True)
    if CACHE_ZIP.exists():
        data = CACHE_ZIP.read_bytes()
    else:
        print(f"downloading {SOURCE_URL} ...")
        with urllib.request.urlopen(SOURCE_URL) as resp:
            data = resp.read()
        CACHE_ZIP.write_bytes(data)
    digest = hashlib.sha256(data).hexdigest()
    if digest != EXPECTED_SHA256:
        raise SystemExit(
            f"SHA256 mismatch for {SOURCE_URL}\n"
            f"  expected: {EXPECTED_SHA256}\n"
            f"  got:      {digest}\n"
            "This means CMS changed the file, or the cached copy at "
            f"{CACHE_ZIP} is stale/corrupt (delete it and rerun to "
            "re-download). If this is a deliberate refresh to a new "
            "fiscal year's file, update EXPECTED_SHA256 to this value "
            "once you've confirmed it's the file you intended."
        )
    return data


def parse_order_file(zip_bytes: bytes) -> list[tuple[str, str, str]]:
    """Returns (icd10_dotted, billable, description) rows, in the
    order file's own order (which is already ICD-10's canonical
    chapter/category/code order -- not re-sorted)."""
    with zipfile.ZipFile(io.BytesIO(zip_bytes)) as zf:
        text = zf.read(ZIP_MEMBER).decode("utf-8")
    rows = []
    for line in text.splitlines():
        if not line.strip():
            continue
        code = line[CODE].strip()
        billable = line[BILLABLE]
        desc = line[LONG_DESC].strip()
        rows.append((dotted(code), billable, desc))
    return rows


def esc(s: str) -> str:
    return s.replace("\\", "\\\\").replace("'", "''")


def write_sql(rows: list[tuple[str, str, str]]) -> None:
    with open(OUTPUT_SQL, "w", encoding="utf-8") as f:
        f.write(
            "-- Full ICD-10 code/description reference table, generated by\n"
            "-- build_dim_icd10.py from CMS's official ICD-10-CM order file\n"
            f"-- (FY2027 release, source ZIP sha256 {EXPECTED_SHA256}) --\n"
            "-- see that script's own docstring for how to regenerate this\n"
            "-- for a later fiscal year, and for the one confirmed coverage\n"
            "-- gap (U04.9 / SARS, a WHO-only code ICD-10-CM never carried).\n"
            "-- Every row here is reproducible from that one pinned source\n"
            "-- file -- nothing in this file is hand-edited.\n"
            "CREATE TABLE IF NOT EXISTS gold.dim_icd10 (\n"
            "    `icd10` VARCHAR(16) PRIMARY KEY,\n"
            "    `description` VARCHAR(500),\n"
            "    `billable` TINYINT(1)\n"
            ") ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;\n\n"
            "TRUNCATE TABLE gold.dim_icd10;\n\n"
            "INSERT INTO gold.dim_icd10 (`icd10`, `description`, `billable`) VALUES\n"
        )
        chunk_size = 500
        for start in range(0, len(rows), chunk_size):
            chunk = rows[start : start + chunk_size]
            lines = [
                f"    ('{esc(code)}', '{esc(desc)}', {billable})"
                for code, billable, desc in chunk
            ]
            f.write(",\n".join(lines))
            f.write(";\n" if start + chunk_size >= len(rows) else ";\nINSERT INTO gold.dim_icd10 (`icd10`, `description`, `billable`) VALUES\n")
    print(f"wrote {OUTPUT_SQL} ({len(rows)} rows)")


if __name__ == "__main__":
    zip_bytes = fetch_zip_bytes()
    rows = parse_order_file(zip_bytes)
    write_sql(rows)
