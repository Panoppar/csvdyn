"""Scripted Metabase setup: completes first-run setup (admin user + the
gold MySQL connection), deletes every existing question and dashboard,
then rebuilds a fresh set of three dashboards -- "Home Overview", "ICD-10
Search", and "OPD Waiting Time" -- modeled on a reference hospital
dashboard's layout (screenshots a person shared in conversation), wired
to this project's own gold tables and data, not the reference's real
numbers.

A fourth dashboard shown in that reference ("Fund Transfer / claim
data") is deliberately NOT rebuilt here: no file type or gold table in
this project covers fund transfers/insurance claims, and reproducing it
would mean fabricating a whole new data domain -- skipped by the
person's own choice when asked.

Gold is row-level ("as-is", not aggregated) -- see
pipeline/sql/gold/*.sql: every gold table is a straight (optionally
enriched/joined) copy of its matching silver table, one row per visit/
admission/appointment, with no GROUP BY anywhere in the pipeline layer.
Every question below does its own aggregation in SQL against those
row-level tables. The real consequence: gold now carries hashed HN/VN/
AN at row granularity (same as silver), not just aggregate counts --
Metabase viewers can see individual (hashed) visit rows, not only
summary statistics.

Uses only the Python standard library (urllib) against Metabase's own
REST API -- no browser automation, no extra dependencies. Re-running
this script deletes and recreates every question/dashboard again (not
just these three) -- it is meant to fully reset Metabase's content, not
to coexist with manually-added questions.

Run from the data_platform/ directory (reads METABASE_DB_PASSWORD and
METABASE_URL from .env / environment):

    ..\\.venv\\Scripts\\python.exe metabase\\setup_metabase.py
"""

from __future__ import annotations

import io
import json
import os
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

# Several question/dashboard names are Thai (captured from the Metabase
# GUI -- see QUESTIONS/DASHBOARDS below). On Windows, stdout defaults to
# the system codepage (e.g. cp1252), which can't encode them and crashes
# mid-run with UnicodeEncodeError -- force UTF-8 so logging never breaks
# a rebuild partway through again.
if sys.stdout.encoding is None or sys.stdout.encoding.lower() != "utf-8":
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8")

METABASE_URL = os.environ.get("METABASE_URL", "http://localhost:3000")
ADMIN_EMAIL = os.environ.get("METABASE_ADMIN_EMAIL", "admin@csvdyn.local")
ADMIN_PASSWORD = os.environ.get("METABASE_ADMIN_PASSWORD", "CsvdynAdmin!2026")
GOLD_DB_NAME = "gold"
EXPECTED_GOLD_TABLES = 16


def _load_env_file(path: Path) -> dict:
    values = {}
    if not path.exists():
        return values
    for line in path.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, _, value = line.partition("=")
        values[key.strip()] = value.strip()
    return values


_env_file = _load_env_file(Path(__file__).resolve().parent.parent / ".env")
METABASE_DB_PASSWORD = os.environ.get("METABASE_DB_PASSWORD") or _env_file.get("METABASE_DB_PASSWORD")
if not METABASE_DB_PASSWORD:
    sys.exit("METABASE_DB_PASSWORD not set (checked env and ../.env)")


def log(msg: str) -> None:
    print(f"[setup_metabase] {msg}", flush=True)


def api(method: str, path: str, body: dict | None = None, session: str | None = None) -> dict:
    url = f"{METABASE_URL}{path}"
    data = json.dumps(body).encode("utf-8") if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if session:
        req.add_header("X-Metabase-Session", session)
    try:
        with urllib.request.urlopen(req) as resp:
            raw = resp.read()
            return json.loads(raw) if raw else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"{method} {path} -> HTTP {e.code}: {detail}") from None


def _gold_connection_details() -> dict:
    return {
        "host": "mysql",
        "port": 3306,
        "dbname": GOLD_DB_NAME,
        "user": "metabase",
        "password": METABASE_DB_PASSWORD,
        "ssl": False,
        "tunnel-enabled": False,
        # MySQL 8's default caching_sha2_password auth needs either SSL
        # or RSA public-key retrieval to exchange credentials; this
        # stack runs without SSL between containers, so allow the key
        # retrieval instead (same underlying issue the pipeline service
        # hit with PyMySQL -- see data_platform/README.md).
        "additional-options": "allowPublicKeyRetrieval=true&useSSL=false",
    }


def get_session() -> str:
    props = api("GET", "/api/session/properties")
    if not props.get("has-user-setup"):
        log("running first-time setup (admin user + gold database connection)")
        result = api(
            "POST",
            "/api/setup",
            {
                "token": props["setup-token"],
                "user": {
                    "first_name": "csvdyn",
                    "last_name": "Admin",
                    "email": ADMIN_EMAIL,
                    "password": ADMIN_PASSWORD,
                },
                "prefs": {"site_name": "csvdyn Dashboards", "site_locale": "en", "allow_tracking": False},
                "database": {
                    "engine": "mysql",
                    "name": GOLD_DB_NAME,
                    "details": _gold_connection_details(),
                },
            },
        )
        return result["id"]

    log("already set up -- logging in as admin")
    result = api("POST", "/api/session", {"username": ADMIN_EMAIL, "password": ADMIN_PASSWORD})
    return result["id"]


def find_or_create_gold_database(session: str) -> int:
    databases = api("GET", "/api/database", session=session).get("data", [])
    for db in databases:
        if db["name"] == GOLD_DB_NAME:
            return db["id"]
    log("gold database connection missing -- creating it")
    result = api(
        "POST",
        "/api/database",
        {"engine": "mysql", "name": GOLD_DB_NAME, "details": _gold_connection_details()},
        session=session,
    )
    return result["id"]


def wait_for_tables(session: str, db_id: int, expected_count: int, timeout_s: int = 60) -> dict[str, int]:
    """Triggers a schema sync and polls until Metabase's cached table
    list has settled on EXACTLY expected_count tables -- not merely
    ">=", which would (and once did) silently match against a stale
    cached list from before gold's table set changed, returning before
    the real sync had actually finished.
    """
    api("POST", f"/api/database/{db_id}/sync_schema", session=session)
    deadline = time.time() + timeout_s
    tables: dict[str, int] = {}
    time.sleep(3)  # give the just-triggered sync a moment before the first check
    while time.time() < deadline:
        meta = api("GET", f"/api/database/{db_id}/metadata", session=session)
        tables = {t["name"]: t["id"] for t in meta.get("tables", [])}
        if len(tables) == expected_count:
            return tables
        time.sleep(3)
    raise RuntimeError(
        f"found {len(tables)} tables after {timeout_s}s, expected exactly {expected_count}: {sorted(tables)}"
    )


def delete_all_existing_content(session: str) -> None:
    """Hard-deletes every existing question and dashboard. This script
    is meant to fully reset Metabase's content on each run, not merge
    with whatever was there before.
    """
    cards = api("GET", "/api/card", session=session)
    for card in cards:
        api("DELETE", f"/api/card/{card['id']}", session=session)
    log(f"deleted {len(cards)} existing question(s)")

    dashboards = api("GET", "/api/dashboard", session=session)
    for dash in dashboards:
        api("DELETE", f"/api/dashboard/{dash['id']}", session=session)
    log(f"deleted {len(dashboards)} existing dashboard(s)")


# ---------------------------------------------------------------------------
# Question definitions
#
# Modeled on a reference hospital dashboard's screenshots (layout, KPI
# types, Thai labels) -- NOT on that reference's real data. Every query
# here reads this project's own gold tables, built from fully synthetic
# mock_data/. Some KPIs visible in the reference have no equivalent here
# and are intentionally left out (see data_platform/README.md): ER
# volume, OPD treatment cost, bed availability/occupancy %, AdjRW, and
# the whole Fund Transfer dashboard -- none of that data exists in this
# project's file types.
# ---------------------------------------------------------------------------

# Gold is row-level (as-is, no GROUP BY anywhere in pipeline/sql/gold/)
# -- every aggregation below happens in the question's own SQL, reading
# straight from gold's per-visit/per-admission rows.
#
# (table_name, question_name, display_type, sql, description)
QUESTIONS = [
    # --- Home Overview ------------------------------------------------
    (
        "outpatientstatistics", "KPI: OPD Visits (Total)", "scalar",
        "SELECT COUNT(*) AS opd_visits FROM gold.outpatientstatistics",
        "Total outpatient visits across the whole dataset.",
    ),
    (
        "appointment_list", "KPI: Appointments (Total)", "scalar",
        "SELECT COUNT(*) AS appointments FROM gold.appointment_list",
        "Total scheduled appointments across the whole dataset.",
    ),
    (
        "appointment_list", "KPI: Appointment No-Show Rate", "scalar",
        "SELECT ROUND(100.0 * SUM(CASE WHEN status = 'no-show' THEN 1 ELSE 0 END) / COUNT(*), 1) AS noshow_rate_pct "
        "FROM gold.appointment_list",
        "Share of scheduled appointments where the patient did not show up, overall.",
    ),
    (
        "patient_on_wards", "KPI: IPD Admissions (Total)", "scalar",
        "SELECT COUNT(*) AS ipd_admissions FROM gold.patient_on_wards",
        "Total inpatient admissions across the whole dataset.",
    ),
    (
        "patient_on_wards", "KPI: IPD Average Length of Stay", "scalar",
        "SELECT ROUND(AVG(los), 1) AS avg_los_days FROM gold.patient_on_wards",
        "Average length of stay across all admissions, in days.",
    ),
    (
        "referoutstatistic", "KPI: Referrals Out (Total)", "scalar",
        "SELECT COUNT(*) AS referrals_out FROM gold.referoutstatistic",
        "Total visits referred out to another facility.",
    ),
    (
        "hours_of_day", "OPD Visits by Hour of Day", "bar",
        "SELECT h.hour_label AS hour_of_day, COUNT(p.`no`) AS visit_count "
        "FROM gold.hours_of_day h "
        "LEFT JOIN gold.patient_waiting_time_statistics_op p ON HOUR(p.`arrived`) = h.hour_of_day "
        "GROUP BY h.hour_of_day, h.hour_label ORDER BY h.hour_of_day",
        "Intraday OPD arrival pattern -- only OPD is available; this project has no ER or IPD hourly data. "
        "LEFT JOINs against gold.hours_of_day so every hour shows (as zero), even ones with no visits at all -- "
        "a plain GROUP BY would silently drop hours with zero rows instead of showing them as zero.",
    ),
    (
        # Built in the Metabase GUI (native SQL question), captured here
        # verbatim via the API. Same hours_of_day LEFT JOIN pattern as
        # "OPD Visits by Hour of Day" above, but keyed on `regis`
        # (registration time) instead of `arrived`, and filtered to just
        # today (CURDATE()) -- a rolling "today so far" view rather than
        # the whole dataset.
        "hours_of_day", "สถิติจำนวนผู้เข้ารับบริการ OPD รายชั่วโมงวันนี้", "line",
        "SELECT\r\n    h.`hour_of_day`,\r\n    h.`hour_label`,\r\n    COUNT(p.`regis`) AS total_registrations\r\n"
        "FROM hours_of_day AS h\r\nLEFT JOIN patient_waiting_time_statistics_op AS p\r\n"
        "    ON HOUR(p.`regis`) = h.`hour_of_day`\r\n"
        "    AND DATE(p.`visit_date`) = CURDATE()\r\n"
        "GROUP BY\r\n    h.`hour_of_day`,\r\n    h.`hour_label`\r\nORDER BY\r\n    h.`hour_of_day`;",
        "OPD registrations by hour, for today (CURDATE()) only -- a rolling 'today so far' view, "
        "not placed on any dashboard yet when this was captured; added to Home Overview as a judgment call "
        "(right after the all-time hourly chart) -- move it if that's not where it belongs.",
    ),
    (
        "outpatientstatistics", "OPD Visits per Day (Trend)", "line",
        "SELECT `date`, COUNT(*) AS visit_count FROM gold.outpatientstatistics GROUP BY `date` ORDER BY `date`",
        "Daily outpatient visit volume across the whole dataset.",
    ),
    (
        "outpatientstatistics", "OPD Patient Mix by Payor", "pie",
        "SELECT payor, COUNT(*) AS visit_count FROM gold.outpatientstatistics "
        "WHERE payor IS NOT NULL GROUP BY payor ORDER BY visit_count DESC",
        "OPD visit share by payor scheme, across the whole dataset (not just 'today').",
    ),
    # --- ICD-10 Search --------------------------------------------------
    (
        "outpatientstatistics", "KPI: Distinct ICD-10 Codes (OPD)", "scalar",
        "SELECT COUNT(DISTINCT icd10) AS code_count FROM gold.outpatientstatistics WHERE icd10 IS NOT NULL",
        "Distinct ICD-10 codes seen across OPD visits. (This project's mock diagnosis catalog has 24 OPD "
        "codes, far fewer than a real hospital's full ICD-10 usage -- a scale difference worth knowing, not a bug.)",
    ),
    (
        "outpatientstatistics", "KPI: Patients Served (Distinct HN)", "scalar",
        "SELECT COUNT(DISTINCT hn) AS distinct_patients FROM gold.outpatientstatistics WHERE icd10 IS NOT NULL",
        "Distinct patients with at least one OPD diagnosis recorded.",
    ),
    (
        "outpatientstatistics", "KPI: Total OPD Visits (with diagnosis)", "scalar",
        "SELECT COUNT(*) AS total_visits FROM gold.outpatientstatistics WHERE icd10 IS NOT NULL",
        "Total OPD visits with a recorded ICD-10 code.",
    ),
    (
        "outpatientstatistics", "KPI: Most Frequent Diagnosis", "scalar",
        "SELECT CONCAT('[', icd10, '] ', COALESCE(problem, icd10)) AS top_diagnosis "
        "FROM gold.outpatientstatistics WHERE icd10 IS NOT NULL "
        "GROUP BY icd10, problem ORDER BY COUNT(*) DESC LIMIT 1",
        "The single most frequent OPD diagnosis by visit count.",
    ),
    (
        "outpatientstatistics", "Top 20 ICD-10 Codes (Visits vs. Patients)", "bar",
        "SELECT CONCAT('[', icd10, '] ', COALESCE(problem, icd10)) AS diagnosis, "
        "COUNT(*) AS visit_count, COUNT(DISTINCT hn) AS distinct_patients "
        "FROM gold.outpatientstatistics WHERE icd10 IS NOT NULL "
        "GROUP BY icd10, problem ORDER BY visit_count DESC LIMIT 20",
        "Visit count and distinct-patient count per diagnosis, most frequent first.",
    ),
    (
        # MySQL rejects a bare "... ORDER BY ... LIMIT ... UNION ALL ..."
        # -- the first branch's ORDER BY/LIMIT must be parenthesized, or
        # it's a syntax error (caught by actually running this card in
        # the browser: "There was a problem displaying this chart").
        "outpatientstatistics", "Top 5 Diagnoses Share (vs. All Others)", "pie",
        "(SELECT COALESCE(problem, icd10) AS diagnosis, COUNT(*) AS visit_count "
        "FROM gold.outpatientstatistics WHERE icd10 IS NOT NULL "
        "GROUP BY icd10, problem ORDER BY visit_count DESC LIMIT 5) "
        "UNION ALL "
        "SELECT 'All other diagnoses' AS diagnosis, "
        "  (SELECT COUNT(*) FROM gold.outpatientstatistics WHERE icd10 IS NOT NULL) "
        "  - (SELECT SUM(visit_count) FROM ("
        "       SELECT COUNT(*) AS visit_count FROM gold.outpatientstatistics WHERE icd10 IS NOT NULL "
        "       GROUP BY icd10 ORDER BY visit_count DESC LIMIT 5"
        "     ) top5) AS visit_count",
        "The top 5 diagnoses by visit count, against everything else combined.",
    ),
    (
        "outpatientstatistics", "Top 10 Diagnoses (Ranked Table)", "table",
        "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
        "COALESCE(problem, '(no description available)') AS problem, "
        "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS visit_count "
        "FROM gold.outpatientstatistics WHERE icd10 IS NOT NULL "
        "GROUP BY icd10, problem ORDER BY visit_count DESC LIMIT 10",
        "Ranked top-10 OPD diagnoses with both distinct-patient and visit counts.",
    ),
    # --- OPD Waiting Time ------------------------------------------------
    (
        "patient_waiting_time_statistics_op", "KPI: Avg Screening Wait (min)", "scalar",
        "SELECT ROUND(AVG(screening_wait_min), 1) AS avg_min FROM gold.patient_waiting_time_statistics_op",
        "Average wait from registration to arrival/triage, in minutes.",
    ),
    (
        "patient_waiting_time_statistics_op", "KPI: Avg History-Taking Wait (min)", "scalar",
        "SELECT ROUND(AVG(history_taking_wait_min), 1) AS avg_min FROM gold.patient_waiting_time_statistics_op",
        "Average wait from arrival to being sent to the doctor's queue, in minutes.",
    ),
    (
        "patient_waiting_time_statistics_op", "KPI: Avg Wait for Doctor (min)", "scalar",
        "SELECT ROUND(AVG(doctor_wait_min), 1) AS avg_min FROM gold.patient_waiting_time_statistics_op",
        "Average wait from being queued to consultation start, in minutes.",
    ),
    (
        "patient_waiting_time_statistics_op", "KPI: Avg Consultation Duration (min)", "scalar",
        "SELECT ROUND(AVG(consultation_min), 1) AS avg_min FROM gold.patient_waiting_time_statistics_op",
        "Average consultation duration, in minutes.",
    ),
    (
        "patient_waiting_time_statistics_op", "KPI: Avg Wait for Medicine (min)", "scalar",
        "SELECT ROUND(AVG(pharmacy_wait_min), 1) AS avg_min FROM gold.patient_waiting_time_statistics_op",
        "Average wait at the pharmacy after financial discharge, in minutes.",
    ),
    (
        "patient_waiting_time_statistics_op", "KPI: Avg Wait for Billing (min)", "scalar",
        "SELECT ROUND(AVG(billing_wait_min), 1) AS avg_min FROM gold.patient_waiting_time_statistics_op",
        "Average wait between medical and financial discharge, in minutes.",
    ),
    (
        "patient_waiting_time_statistics_op", "KPI: Avg Total Visit Duration (min)", "scalar",
        "SELECT ROUND(AVG(total_wait_min), 1) AS avg_min FROM gold.patient_waiting_time_statistics_op",
        "Average total elapsed time from registration to medicine dispense, in minutes.",
    ),
    (
        # Replaced in the Metabase GUI (last-7-days view instead of
        # whole-history) -- captured here verbatim via the API so a
        # fresh `docker compose up` + this script reproduces it exactly.
        "patient_waiting_time_statistics_op", "กราฟแสดงระยะเวลารอคอยรายวัน (นาที) แยกแต่ละขั้นตอน", "line",
        "SELECT\r\n    visit_date,\r\n    ROUND(AVG(screening_wait_min), 1) AS screening_wait_min,\r\n"
        "    ROUND(AVG(history_taking_wait_min), 1) AS history_taking_wait_min,\r\n"
        "    ROUND(AVG(doctor_wait_min), 1) AS doctor_wait_min,\r\n"
        "    ROUND(AVG(consultation_min), 1) AS consultation_min,\r\n"
        "    ROUND(AVG(billing_wait_min), 1) AS billing_wait_min,\r\n"
        "    ROUND(AVG(pharmacy_wait_min), 1) AS pharmacy_wait_min,\r\n"
        "    ROUND(AVG(total_wait_min), 1) AS total_wait_min\r\n"
        "FROM gold.patient_waiting_time_statistics_op\r\n"
        "WHERE DATE(visit_date) >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)\r\n"
        "  AND DATE(visit_date) <= CURDATE()\r\n"
        "GROUP BY\r\n    visit_date\r\nORDER BY\r\n    visit_date;",
        "All six wait stages plus the total, averaged per day, for the last 7 days only "
        "(CURDATE()-relative -- this is a rolling window, not a fixed historical range).",
    ),
    (
        "patient_waiting_time_statistics_op", "12-Month Waiting Time Summary", "table",
        "SELECT DATE_FORMAT(visit_date, '%Y-%m') AS `month`, "
        "ROUND(AVG(screening_wait_min), 1) AS screening, ROUND(AVG(history_taking_wait_min), 1) AS history_taking, "
        "ROUND(AVG(doctor_wait_min), 1) AS wait_for_doctor, ROUND(AVG(consultation_min), 1) AS consultation, "
        "ROUND(AVG(billing_wait_min), 1) AS billing, ROUND(AVG(pharmacy_wait_min), 1) AS pharmacy, "
        "ROUND(AVG(total_wait_min), 1) AS total "
        "FROM gold.patient_waiting_time_statistics_op GROUP BY DATE_FORMAT(visit_date, '%Y-%m') "
        "ORDER BY `month` DESC LIMIT 12",
        "Monthly average of every wait stage, most recent month first.",
    ),
    # --- OPD POV (dedicated dashboard; some of these also appear on
    # Home Overview / ICD-10 Search, reused there by name) --------------
    (
        "outpatientstatistics", "OPD: Age Distribution", "bar",
        "SELECT age, COUNT(*) AS visit_count FROM gold.outpatientstatistics "
        "WHERE age IS NOT NULL AND age != '' GROUP BY age ORDER BY age",
        "OPD visit count per age band. String ordering matches chronological order here because every band "
        "is zero-padded two digits (00-04, 05-09, ..., 60+).",
    ),
    (
        "appointment_list", "OPD: Gender Distribution (Appointments)", "pie",
        "SELECT gender, COUNT(*) AS appointment_count FROM gold.appointment_list "
        "WHERE gender IS NOT NULL AND gender != '' GROUP BY gender",
        "Gender mix from appointment records -- outpatientstatistics itself has no gender column "
        "(dropped/never collected by that rule), so this is the closest OPD-adjacent signal available.",
    ),
    (
        "outpatientstatistics", "OPD: Monthly Visit Trend", "line",
        "SELECT DATE_FORMAT(`date`, '%Y-%m') AS `month`, COUNT(*) AS visit_count "
        "FROM gold.outpatientstatistics GROUP BY `month` ORDER BY `month`",
        "OPD visit volume by month, across the whole dataset.",
    ),
    (
        "outpatientstatistics", "OPD: Visits by Payor Over Time", "area",
        "SELECT DATE_FORMAT(`date`, '%Y-%m') AS `month`, payor, COUNT(*) AS visit_count "
        "FROM gold.outpatientstatistics WHERE payor IS NOT NULL "
        "GROUP BY `month`, payor ORDER BY `month`",
        "Monthly OPD visit volume broken out by payor scheme.",
    ),
    (
        "appointment_list", "OPD: Appointment Status Breakdown", "pie",
        "SELECT status, COUNT(*) AS appointment_count FROM gold.appointment_list "
        "WHERE status IS NOT NULL GROUP BY status ORDER BY appointment_count DESC",
        "Share of appointments by outcome status (confirmed/completed/cancelled/no-show/pending).",
    ),
    (
        "revisit_48hr", "OPD: Revisits by Month (48hr vs 72hr)", "bar",
        "SELECT DATE_FORMAT(last_visit_date, '%Y-%m') AS `month`, '48hr' AS revisit_kind, COUNT(*) AS revisit_count "
        "FROM gold.revisit_48hr WHERE last_visit_date IS NOT NULL GROUP BY `month` "
        "UNION ALL "
        "SELECT DATE_FORMAT(last_visit_date, '%Y-%m') AS `month`, '72hr' AS revisit_kind, COUNT(*) AS revisit_count "
        "FROM gold.revisit_72hr WHERE last_visit_date IS NOT NULL GROUP BY `month` "
        "ORDER BY `month`",
        "Unplanned OPD revisits within 48 or 72 hours of a prior visit, by the month of that PRIOR visit "
        "(the revisit's own date isn't available in both report shapes -- see SECURITY.md/gold notes).",
    ),
    (
        "referoutstatistic", "OPD: Referral Category Breakdown", "pie",
        "SELECT refer_category, COUNT(*) AS referral_count FROM gold.referoutstatistic "
        "WHERE refer_category IS NOT NULL GROUP BY refer_category",
        "Share of referrals-out by urgency category (elective/urgent/emergency).",
    ),
    (
        "referoutstatistic", "OPD: Referrals by Month", "line",
        "SELECT DATE_FORMAT(visit_date, '%Y-%m') AS `month`, COUNT(*) AS referral_count "
        "FROM gold.referoutstatistic GROUP BY `month` ORDER BY `month`",
        "Visits referred out to another facility, by month.",
    ),
    (
        "drugdispense_by_benefits", "OPD: Top Dispensed Drugs", "bar",
        "SELECT drug_name, SUM(quantity) AS total_quantity, SUM(value) AS total_value, SUM(cost) AS total_cost "
        "FROM gold.drugdispense_by_benefits WHERE drug_name IS NOT NULL "
        "GROUP BY drug_name ORDER BY total_quantity DESC LIMIT 15",
        "Top drugs by dispensed quantity. No date, patient, or OPD/IPD distinction exists in this source "
        "file's own schema (see config/rules.yaml) -- this is a pharmacy-wide ledger, not OPD-specific.",
    ),
]

DASHBOARDS = {
    "Home Overview": [
        "KPI: OPD Visits (Total)", "KPI: Appointments (Total)", "KPI: Appointment No-Show Rate",
        "KPI: IPD Admissions (Total)", "KPI: IPD Average Length of Stay", "KPI: Referrals Out (Total)",
        "OPD Visits by Hour of Day", "สถิติจำนวนผู้เข้ารับบริการ OPD รายชั่วโมงวันนี้",
        "OPD Visits per Day (Trend)", "OPD Patient Mix by Payor",
    ],
    "ICD-10 Search": [
        "KPI: Distinct ICD-10 Codes (OPD)", "KPI: Patients Served (Distinct HN)",
        "KPI: Total OPD Visits (with diagnosis)", "KPI: Most Frequent Diagnosis",
        "Top 20 ICD-10 Codes (Visits vs. Patients)", "Top 5 Diagnoses Share (vs. All Others)",
        "Top 10 Diagnoses (Ranked Table)",
        # Both share one dashboard-level Month filter, wired in main()
        # via wire_shared_month_filter() -- picking a month updates both.
        "ICD-10 Rank - OPD (by Month)", "ICD-10 Rank - IPD (by Month)",
        # Fixed rolling window (no filter needed) -- always the last 3
        # full calendar months, computed from CURDATE() on every run.
        "ICD-10 Rank - OPD (Last 3 Full Months)", "ICD-10 Rank - IPD (Last 3 Full Months)",
    ],
    # Renamed from "OPD Waiting Time" and rearranged in the Metabase GUI
    # -- captured here with its exact (row, col, size_x, size_y) layout
    # on Metabase's 24-column grid, not the auto-stacked default, so a
    # fresh rebuild reproduces the real arrangement, not an approximation.
    "เวลารอคอย": [
        ("KPI: Avg Total Visit Duration (min)", 0, 0, 24, 2),
        ("KPI: Avg Screening Wait (min)", 2, 0, 4, 3),
        ("KPI: Avg History-Taking Wait (min)", 2, 4, 4, 3),
        ("KPI: Avg Wait for Doctor (min)", 2, 8, 4, 3),
        ("KPI: Avg Consultation Duration (min)", 2, 12, 4, 3),
        ("KPI: Avg Wait for Billing (min)", 2, 16, 4, 3),
        ("KPI: Avg Wait for Medicine (min)", 2, 20, 4, 3),
        ("กราฟแสดงระยะเวลารอคอยรายวัน (นาที) แยกแต่ละขั้นตอน", 5, 0, 24, 8),
        ("12-Month Waiting Time Summary", 13, 0, 24, 10),
    ],
    # New dashboard built in the GUI, reusing the same two month-
    # filterable rank cards already on "ICD-10 Search" -- its own
    # separate shared Month filter ("เดือน") is wired in main().
    "รายงานรายเดือน": [
        ("ICD-10 Rank - OPD (by Month)", 0, 0, 24, 8),
        ("ICD-10 Rank - IPD (by Month)", 8, 0, 24, 8),
    ],
    "OPD POV": [
        # Four KPIs reused from Home Overview (same cards, not duplicates).
        "KPI: OPD Visits (Total)", "KPI: Appointments (Total)",
        "KPI: Appointment No-Show Rate", "KPI: Referrals Out (Total)",
        "OPD: Monthly Visit Trend", "OPD: Age Distribution",
        "OPD: Gender Distribution (Appointments)", "OPD: Visits by Payor Over Time",
        "OPD: Appointment Status Breakdown", "OPD: Revisits by Month (48hr vs 72hr)",
        "OPD: Referral Category Breakdown", "OPD: Referrals by Month",
        "OPD: Top Dispensed Drugs",
    ],
}


# Explicit axis/dimension settings for charts whose result columns are
# too ambiguous for Metabase to auto-detect (e.g. two numeric columns
# like hour_of_day/visit_count) -- scalars and tables need none of this.
VIZ_SETTINGS: dict[str, dict] = {
    "OPD Visits by Hour of Day": {"graph.dimensions": ["hour_of_day"], "graph.metrics": ["visit_count"]},
    "OPD Visits per Day (Trend)": {"graph.dimensions": ["visit_date"], "graph.metrics": ["visit_count"]},
    "OPD Patient Mix by Payor": {"pie.dimension": "payor", "pie.metric": "visit_count"},
    "Top 20 ICD-10 Codes (Visits vs. Patients)": {
        "graph.dimensions": ["diagnosis"], "graph.metrics": ["visit_count", "distinct_patients"],
    },
    "Top 5 Diagnoses Share (vs. All Others)": {"pie.dimension": "diagnosis", "pie.metric": "visit_count"},
    "OPD: Age Distribution": {"graph.dimensions": ["age"], "graph.metrics": ["visit_count"]},
    "OPD: Gender Distribution (Appointments)": {"pie.dimension": "gender", "pie.metric": "appointment_count"},
    "OPD: Monthly Visit Trend": {"graph.dimensions": ["month"], "graph.metrics": ["visit_count"]},
    "OPD: Visits by Payor Over Time": {"graph.dimensions": ["month", "payor"], "graph.metrics": ["visit_count"]},
    "OPD: Appointment Status Breakdown": {"pie.dimension": "status", "pie.metric": "appointment_count"},
    "OPD: Revisits by Month (48hr vs 72hr)": {
        "graph.dimensions": ["month", "revisit_kind"], "graph.metrics": ["revisit_count"],
    },
    "OPD: Referral Category Breakdown": {"pie.dimension": "refer_category", "pie.metric": "referral_count"},
    "OPD: Referrals by Month": {"graph.dimensions": ["month"], "graph.metrics": ["referral_count"]},
    "OPD: Top Dispensed Drugs": {"graph.dimensions": ["drug_name"], "graph.metrics": ["total_quantity"]},
    # Captured verbatim from the GUI-built card via the API (exact
    # settings the user ended up with, not just the minimal dimensions/
    # metrics this script would otherwise guess).
    "กราฟแสดงระยะเวลารอคอยรายวัน (นาที) แยกแต่ละขั้นตอน": {
        "graph.dimensions": ["visit_date"],
        "graph.x_axis.axis_enabled": True,
        "graph.x_axis.labels_enabled": True,
        "graph.y_axis.labels_enabled": True,
        "graph.y_axis.auto_range": True,
        "graph.y_axis.auto_split": False,
        "graph.metrics": [
            "screening_wait_min", "history_taking_wait_min", "doctor_wait_min",
            "consultation_min", "billing_wait_min", "pharmacy_wait_min", "total_wait_min",
        ],
    },
    "สถิติจำนวนผู้เข้ารับบริการ OPD รายชั่วโมงวันนี้": {
        "graph.show_goal": False,
        "graph.show_values": True,
        "graph.y_axis.scale": "linear",
        "graph.label_value_frequency": "fit",
        "graph.metrics": ["total_registrations"],
        "graph.y_axis.axis_enabled": True,
        "graph.tooltip_columns": [],
        "graph.y_axis.unpin_from_zero": False,
        "graph.label_value_formatting": "auto",
        "series_settings": {"total_registrations": {"line.interpolate": "cardinal"}},
        "graph.dimensions": ["hour_label"],
    },
}


def create_question(
    session: str, db_id: int, name: str, display: str, sql: str, description: str,
    template_tags: dict | None = None, parameters: list | None = None,
) -> int:
    native = {"query": sql}
    if template_tags:
        native["template-tags"] = template_tags
    payload = {
        "name": name,
        "description": description,
        "dataset_query": {"type": "native", "native": native, "database": db_id},
        "display": display,
        "visualization_settings": VIZ_SETTINGS.get(name, {}),
        "collection_id": None,
    }
    if parameters:
        payload["parameters"] = parameters
    result = api("POST", "/api/card", payload, session=session)
    log(f"created question: {name}")
    return result["id"]


def get_field_id(session: str, db_id: int, table_name: str, column_name: str) -> int:
    """Field IDs are assigned by Metabase's own sync and are NOT stable
    across machines/rebuilds -- always looked up at runtime here, never
    hardcoded, so a field-filter question still works after a fresh
    `docker compose up` + rebuild on a different machine.
    """
    meta = api("GET", f"/api/database/{db_id}/metadata", session=session)
    for t in meta["tables"]:
        if t["name"] == table_name:
            for f in t["fields"]:
                if f["name"] == column_name:
                    return f["id"]
    raise RuntimeError(f"field {table_name}.{column_name} not found in gold metadata")


def build_month_filter(tag_name: str, field_id: int) -> tuple[dict, list]:
    """A Metabase native-query 'Field Filter' template tag bound to a
    real column, rendered as a Month-and-Year picker. Used with
    `[[AND {{tag_name}}]]` in the SQL so the filter is optional -- leave
    it blank to see all-time results, pick a month to narrow to it.

    Returns (template_tags, parameters) -- both go on the card, and MUST
    share the same id, or Metabase won't treat them as the same filter
    (and a dashboard-level filter mapped to this card's parameter id
    would silently fail to connect).
    """
    tag_id = str(uuid.uuid4())
    display_name = tag_name.replace("_", " ").title()
    template_tags = {
        tag_name: {
            "id": tag_id,
            "name": tag_name,
            "display-name": display_name,
            "type": "dimension",
            "dimension": ["field", field_id, None],
            "widget-type": "date/month-year",
            "default": None,
        }
    }
    parameters = [{
        "id": tag_id,
        "type": "date/month-year",
        "target": ["dimension", ["template-tag", tag_name]],
        "name": display_name,
        "slug": tag_name,
    }]
    return template_tags, parameters


def create_dashboard(session: str, name: str, items: list, card_ids_by_name: dict[str, int]) -> int:
    """Each item in `items` is either a plain question-name string (gets
    an auto-computed two-column stacked position, the original simple
    behavior) or a (question_name, row, col, size_x, size_y) tuple for an
    exact captured layout -- used to faithfully reproduce a dashboard
    that was manually rearranged in the GUI (Metabase's 24-column grid).
    """
    result = api("POST", "/api/dashboard", {"name": name}, session=session)
    dashboard_id = result["id"]
    log(f"created dashboard: {name}")

    dashcards = []
    auto_row = 0
    auto_i = 0
    for item in items:
        if isinstance(item, tuple):
            question_name, row, col, size_x, size_y = item
        else:
            question_name = item
            col = (auto_i % 2) * 12
            if auto_i % 2 == 0 and auto_i > 0:
                auto_row += 8
            row, size_x, size_y = auto_row, 12, 8
            auto_i += 1
        dashcards.append({
            "id": -(len(dashcards) + 1),
            "card_id": card_ids_by_name[question_name],
            "row": row,
            "col": col,
            "size_x": size_x,
            "size_y": size_y,
        })
    api("PUT", f"/api/dashboard/{dashboard_id}", {"dashcards": dashcards}, session=session)
    return dashboard_id


# ICD-10 ranking by month, for OPD and IPD, built from each one's own
# row-level gold table (not the hospital's pre-aggregated top-N
# reports, which have no date column at all). The Month filter is
# optional ([[AND ...]]) -- leave it blank to see the all-time ranking,
# same as the existing Top 20/Top 10 questions, or pick a month to see
# that month's ranking only.
ICD10_RANK_OPD_SQL = (
    "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
    "COALESCE(problem, '(no description available)') AS problem, "
    "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS visit_count "
    "FROM gold.outpatientstatistics "
    "WHERE icd10 IS NOT NULL [[AND {{opd_month}}]] "
    "GROUP BY icd10, problem ORDER BY visit_count DESC LIMIT 20"
)

ICD10_RANK_IPD_SQL = (
    "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
    "COALESCE(problem, '(no description available)') AS problem, "
    "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS admission_count "
    "FROM gold.patient_on_wards "
    "WHERE icd10 IS NOT NULL [[AND {{ipd_month}}]] "
    "GROUP BY icd10, problem ORDER BY admission_count DESC LIMIT 20"
)

ICD10_RANK_OPD_NAME = "ICD-10 Rank - OPD (by Month)"
ICD10_RANK_IPD_NAME = "ICD-10 Rank - IPD (by Month)"

# Same ranking, but a fixed rolling window instead of a user-picked
# month: the last 3 FULL calendar months, always excluding the current
# (partial) month. The window is computed from CURDATE() every time the
# question runs, so it rolls forward automatically -- no filter widget,
# nothing to pick.
#   window start (inclusive): first day of 3 months ago
#   window end   (exclusive): first day of the current month
ICD10_RANK_OPD_3MO_SQL = (
    "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
    "COALESCE(problem, '(no description available)') AS problem, "
    "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS visit_count "
    "FROM gold.outpatientstatistics "
    "WHERE icd10 IS NOT NULL "
    "AND `date` >= DATE_SUB(DATE_FORMAT(CURDATE(), '%Y-%m-01'), INTERVAL 3 MONTH) "
    "AND `date` < DATE_FORMAT(CURDATE(), '%Y-%m-01') "
    "GROUP BY icd10, problem ORDER BY visit_count DESC LIMIT 20"
)

ICD10_RANK_IPD_3MO_SQL = (
    "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
    "COALESCE(problem, '(no description available)') AS problem, "
    "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS admission_count "
    "FROM gold.patient_on_wards "
    "WHERE icd10 IS NOT NULL "
    "AND `date` >= DATE_SUB(DATE_FORMAT(CURDATE(), '%Y-%m-01'), INTERVAL 3 MONTH) "
    "AND `date` < DATE_FORMAT(CURDATE(), '%Y-%m-01') "
    "GROUP BY icd10, problem ORDER BY admission_count DESC LIMIT 20"
)

ICD10_RANK_OPD_3MO_NAME = "ICD-10 Rank - OPD (Last 3 Full Months)"
ICD10_RANK_IPD_3MO_NAME = "ICD-10 Rank - IPD (Last 3 Full Months)"


def wire_shared_month_filter(
    session: str, dashboard_id: int, mappings: list[tuple[int, str]], filter_name: str = "Month",
) -> None:
    """Adds ONE dashboard-level Month filter and links it to every
    (card_id, template_tag_name) pair in `mappings`, so picking a month
    once updates all of them together -- instead of each card only
    having its own separate filter widget when viewed standalone.
    `filter_name` lets two different dashboards each have their own
    independently-named shared filter over the same cards (e.g. "Month"
    on one, the Thai "เดือน" on another) -- the slug is derived the same
    way Metabase's own GUI derives it (percent-encoded UTF-8 for
    non-ASCII names), so it matches exactly what the GUI would produce.
    """
    filter_slug = urllib.parse.quote(filter_name.strip().lower().replace(" ", "_"))
    shared_param_id = str(uuid.uuid4())
    dashboard = api("GET", f"/api/dashboard/{dashboard_id}", session=session)
    tag_by_card = dict(mappings)

    new_dashcards = []
    for dc in dashboard["dashcards"]:
        entry = {
            "id": dc["id"], "card_id": dc["card_id"], "row": dc["row"], "col": dc["col"],
            "size_x": dc["size_x"], "size_y": dc["size_y"],
        }
        if dc["card_id"] in tag_by_card:
            entry["parameter_mappings"] = [{
                "parameter_id": shared_param_id,
                "card_id": dc["card_id"],
                "target": ["dimension", ["template-tag", tag_by_card[dc["card_id"]]], {"stage-number": 0}],
            }]
        new_dashcards.append(entry)

    api(
        "PUT", f"/api/dashboard/{dashboard_id}",
        {
            "dashcards": new_dashcards,
            "parameters": [{
                "id": shared_param_id, "name": filter_name, "slug": filter_slug, "type": "date/month-year",
                "sectionId": "date", "temporal_units": ["month", "year"],
            }],
        },
        session=session,
    )
    log(f"wired shared Month filter on dashboard {dashboard_id} to {len(tag_by_card)} card(s)")


def main() -> None:
    session = get_session()
    log("authenticated")

    db_id = find_or_create_gold_database(session)
    log(f"gold database id = {db_id}")

    tables = wait_for_tables(session, db_id, expected_count=EXPECTED_GOLD_TABLES)
    log(f"found {len(tables)} tables in gold: {sorted(tables)}")

    delete_all_existing_content(session)

    card_ids_by_name: dict[str, int] = {}
    for table_name, question_name, display, sql, description in QUESTIONS:
        if table_name not in tables:
            log(f"WARNING: table {table_name!r} not found, skipping question {question_name!r}")
            continue
        card_ids_by_name[question_name] = create_question(session, db_id, question_name, display, sql, description)

    opd_tags, opd_params = build_month_filter("opd_month", get_field_id(session, db_id, "outpatientstatistics", "date"))
    ipd_tags, ipd_params = build_month_filter("ipd_month", get_field_id(session, db_id, "patient_on_wards", "date"))
    card_ids_by_name[ICD10_RANK_OPD_NAME] = create_question(
        session, db_id, ICD10_RANK_OPD_NAME, "table", ICD10_RANK_OPD_SQL,
        "Ranked OPD diagnoses by visit count. Leave the Month filter blank for all-time; "
        "pick a month to rank that month only.",
        template_tags=opd_tags, parameters=opd_params,
    )
    card_ids_by_name[ICD10_RANK_IPD_NAME] = create_question(
        session, db_id, ICD10_RANK_IPD_NAME, "table", ICD10_RANK_IPD_SQL,
        "Ranked IPD (admission) diagnoses by admission count. Leave the Month filter blank for all-time; "
        "pick a month to rank that month only.",
        template_tags=ipd_tags, parameters=ipd_params,
    )
    card_ids_by_name[ICD10_RANK_OPD_3MO_NAME] = create_question(
        session, db_id, ICD10_RANK_OPD_3MO_NAME, "table", ICD10_RANK_OPD_3MO_SQL,
        "Ranked OPD diagnoses over the last 3 full calendar months (excludes the current, still-partial "
        "month). The window is computed from CURDATE() every time this runs, so it rolls forward on its own.",
    )
    card_ids_by_name[ICD10_RANK_IPD_3MO_NAME] = create_question(
        session, db_id, ICD10_RANK_IPD_3MO_NAME, "table", ICD10_RANK_IPD_3MO_SQL,
        "Ranked IPD (admission) diagnoses over the last 3 full calendar months (excludes the current, "
        "still-partial month). The window is computed from CURDATE() every time this runs.",
    )

    for dashboard_name, items in DASHBOARDS.items():
        present_items = [
            item for item in items
            if (item[0] if isinstance(item, tuple) else item) in card_ids_by_name
        ]
        dashboard_id = create_dashboard(session, dashboard_name, present_items, card_ids_by_name)
        if dashboard_name == "ICD-10 Search":
            wire_shared_month_filter(session, dashboard_id, [
                (card_ids_by_name[ICD10_RANK_OPD_NAME], "opd_month"),
                (card_ids_by_name[ICD10_RANK_IPD_NAME], "ipd_month"),
            ])
        elif dashboard_name == "รายงานรายเดือน":
            wire_shared_month_filter(
                session, dashboard_id,
                [
                    (card_ids_by_name[ICD10_RANK_OPD_NAME], "opd_month"),
                    (card_ids_by_name[ICD10_RANK_IPD_NAME], "ipd_month"),
                ],
                filter_name="เดือน",
            )

    log("done -- open http://localhost:3000 and sign in as the admin user to see the dashboards")


if __name__ == "__main__":
    main()
