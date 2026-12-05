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

import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

METABASE_URL = os.environ.get("METABASE_URL", "http://localhost:3000")
ADMIN_EMAIL = os.environ.get("METABASE_ADMIN_EMAIL", "admin@csvdyn.local")
ADMIN_PASSWORD = os.environ.get("METABASE_ADMIN_PASSWORD", "CsvdynAdmin!2026")
GOLD_DB_NAME = "gold"
EXPECTED_GOLD_TABLES = 17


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
    api("POST", f"/api/database/{db_id}/sync_schema", session=session)
    deadline = time.time() + timeout_s
    tables: dict[str, int] = {}
    while time.time() < deadline:
        meta = api("GET", f"/api/database/{db_id}/metadata", session=session)
        tables = {t["name"]: t["id"] for t in meta.get("tables", [])}
        if len(tables) >= expected_count:
            return tables
        time.sleep(3)
    raise RuntimeError(f"only found {len(tables)} tables after {timeout_s}s, expected {expected_count}")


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

# (table_name, question_name, display_type, sql, description)
QUESTIONS = [
    # --- Home Overview ------------------------------------------------
    (
        "daily_opd_summary", "KPI: OPD Visits (Total)", "scalar",
        "SELECT SUM(visit_count) AS opd_visits FROM gold.daily_opd_summary",
        "Total outpatient visits across the whole dataset.",
    ),
    (
        "appointment_noshow_rate", "KPI: Appointments (Total)", "scalar",
        "SELECT SUM(total_appointments) AS appointments FROM gold.appointment_noshow_rate",
        "Total scheduled appointments across the whole dataset.",
    ),
    (
        "appointment_noshow_rate", "KPI: Appointment No-Show Rate", "scalar",
        "SELECT ROUND(100.0 * SUM(noshow_count) / NULLIF(SUM(total_appointments), 0), 1) AS noshow_rate_pct "
        "FROM gold.appointment_noshow_rate",
        "Share of scheduled appointments where the patient did not show up, overall.",
    ),
    (
        "ipd_daily_census", "KPI: IPD Admissions (Total)", "scalar",
        "SELECT SUM(admission_count) AS ipd_admissions FROM gold.ipd_daily_census",
        "Total inpatient admissions across the whole dataset.",
    ),
    (
        "ipd_daily_census", "KPI: IPD Average Length of Stay", "scalar",
        "SELECT ROUND(SUM(admission_count * avg_los_days) / NULLIF(SUM(admission_count), 0), 1) AS avg_los_days "
        "FROM gold.ipd_daily_census",
        "Admission-weighted average length of stay, in days.",
    ),
    (
        "referral_summary", "KPI: Referrals Out (Total)", "scalar",
        "SELECT SUM(referral_count) AS referrals_out FROM gold.referral_summary",
        "Total visits referred out to another facility.",
    ),
    (
        "opd_visits_by_hour", "OPD Visits by Hour of Day", "bar",
        "SELECT hour_of_day, visit_count FROM gold.opd_visits_by_hour ORDER BY hour_of_day",
        "Intraday OPD arrival pattern -- only OPD is available; this project has no ER or IPD hourly data.",
    ),
    (
        "daily_opd_summary", "OPD Visits per Day (Trend)", "line",
        "SELECT visit_date, visit_count FROM gold.daily_opd_summary ORDER BY visit_date",
        "Daily outpatient visit volume across the whole dataset.",
    ),
    (
        "opd_payor_mix", "OPD Patient Mix by Payor", "pie",
        "SELECT payor, visit_count FROM gold.opd_payor_mix ORDER BY visit_count DESC",
        "OPD visit share by payor scheme, across the whole dataset (not just 'today').",
    ),
    # --- ICD-10 Search --------------------------------------------------
    (
        "icd10_opd_search", "KPI: Distinct ICD-10 Codes (OPD)", "scalar",
        "SELECT COUNT(*) AS code_count FROM gold.icd10_opd_search",
        "Distinct ICD-10 codes seen across OPD visits. (This project's mock diagnosis catalog has 24 OPD "
        "codes, far fewer than a real hospital's full ICD-10 usage -- a scale difference worth knowing, not a bug.)",
    ),
    (
        "opd_patient_summary", "KPI: Patients Served (Distinct HN)", "scalar",
        "SELECT distinct_patients FROM gold.opd_patient_summary",
        "Distinct patients with at least one OPD diagnosis recorded.",
    ),
    (
        "icd10_opd_search", "KPI: Total OPD Visits (with diagnosis)", "scalar",
        "SELECT SUM(visit_count) AS total_visits FROM gold.icd10_opd_search",
        "Total OPD visits with a recorded ICD-10 code.",
    ),
    (
        "icd10_opd_search", "KPI: Most Frequent Diagnosis", "scalar",
        "SELECT CONCAT('[', icd10, '] ', COALESCE(problem, '(no description available)')) AS top_diagnosis "
        "FROM gold.icd10_opd_search ORDER BY visit_count DESC LIMIT 1",
        "The single most frequent OPD diagnosis by visit count.",
    ),
    (
        "icd10_opd_search", "Top 20 ICD-10 Codes (Visits vs. Patients)", "bar",
        "SELECT CONCAT('[', icd10, '] ', COALESCE(problem, icd10)) AS diagnosis, visit_count, distinct_patients "
        "FROM gold.icd10_opd_search ORDER BY visit_count DESC LIMIT 20",
        "Visit count and distinct-patient count per diagnosis, most frequent first.",
    ),
    (
        "icd10_opd_search", "Top 5 Diagnoses Share (vs. All Others)", "pie",
        "SELECT COALESCE(problem, icd10) AS diagnosis, visit_count FROM gold.icd10_opd_search "
        "ORDER BY visit_count DESC LIMIT 5 "
        "UNION ALL "
        "SELECT 'All other diagnoses' AS diagnosis, "
        "  (SELECT SUM(visit_count) FROM gold.icd10_opd_search) "
        "  - (SELECT SUM(visit_count) FROM (SELECT visit_count FROM gold.icd10_opd_search "
        "     ORDER BY visit_count DESC LIMIT 5) top5) AS visit_count",
        "The top 5 diagnoses by visit count, against everything else combined.",
    ),
    (
        "icd10_opd_search", "Top 10 Diagnoses (Ranked Table)", "table",
        "SELECT ROW_NUMBER() OVER (ORDER BY visit_count DESC) AS `rank`, icd10, "
        "COALESCE(problem, '(no description available)') AS problem, distinct_patients, visit_count "
        "FROM gold.icd10_opd_search ORDER BY visit_count DESC LIMIT 10",
        "Ranked top-10 OPD diagnoses with both distinct-patient and visit counts.",
    ),
    # --- OPD Waiting Time ------------------------------------------------
    (
        "daily_opd_waiting_stages", "KPI: Avg Screening Wait (min)", "scalar",
        "SELECT ROUND(AVG(screening_wait_min), 1) AS avg_min FROM gold.daily_opd_waiting_stages",
        "Average wait from registration to arrival/triage, in minutes.",
    ),
    (
        "daily_opd_waiting_stages", "KPI: Avg History-Taking Wait (min)", "scalar",
        "SELECT ROUND(AVG(history_taking_wait_min), 1) AS avg_min FROM gold.daily_opd_waiting_stages",
        "Average wait from arrival to being sent to the doctor's queue, in minutes.",
    ),
    (
        "daily_opd_waiting_stages", "KPI: Avg Wait for Doctor (min)", "scalar",
        "SELECT ROUND(AVG(doctor_wait_min), 1) AS avg_min FROM gold.daily_opd_waiting_stages",
        "Average wait from being queued to consultation start, in minutes.",
    ),
    (
        "daily_opd_waiting_stages", "KPI: Avg Consultation Duration (min)", "scalar",
        "SELECT ROUND(AVG(consultation_min), 1) AS avg_min FROM gold.daily_opd_waiting_stages",
        "Average consultation duration, in minutes.",
    ),
    (
        "daily_opd_waiting_stages", "KPI: Avg Wait for Medicine (min)", "scalar",
        "SELECT ROUND(AVG(pharmacy_wait_min), 1) AS avg_min FROM gold.daily_opd_waiting_stages",
        "Average wait at the pharmacy after financial discharge, in minutes.",
    ),
    (
        "daily_opd_waiting_stages", "KPI: Avg Wait for Billing (min)", "scalar",
        "SELECT ROUND(AVG(billing_wait_min), 1) AS avg_min FROM gold.daily_opd_waiting_stages",
        "Average wait between medical and financial discharge, in minutes.",
    ),
    (
        "daily_opd_waiting_stages", "KPI: Avg Total Visit Duration (min)", "scalar",
        "SELECT ROUND(AVG(total_wait_min), 1) AS avg_min FROM gold.daily_opd_waiting_stages",
        "Average total elapsed time from registration to medicine dispense, in minutes.",
    ),
    (
        "daily_opd_waiting_stages", "Daily Waiting Time Trend (All Stages)", "line",
        "SELECT visit_date, screening_wait_min, history_taking_wait_min, doctor_wait_min, "
        "consultation_min, billing_wait_min, pharmacy_wait_min, total_wait_min "
        "FROM gold.daily_opd_waiting_stages ORDER BY visit_date",
        "All six wait stages plus the total, by day, across the whole dataset.",
    ),
    (
        "daily_opd_waiting_stages", "12-Month Waiting Time Summary", "table",
        "SELECT DATE_FORMAT(visit_date, '%Y-%m') AS `month`, "
        "ROUND(AVG(screening_wait_min), 1) AS screening, ROUND(AVG(history_taking_wait_min), 1) AS history_taking, "
        "ROUND(AVG(doctor_wait_min), 1) AS wait_for_doctor, ROUND(AVG(consultation_min), 1) AS consultation, "
        "ROUND(AVG(billing_wait_min), 1) AS billing, ROUND(AVG(pharmacy_wait_min), 1) AS pharmacy, "
        "ROUND(AVG(total_wait_min), 1) AS total "
        "FROM gold.daily_opd_waiting_stages GROUP BY DATE_FORMAT(visit_date, '%Y-%m') ORDER BY `month` DESC LIMIT 12",
        "Monthly average of every wait stage, most recent month first.",
    ),
]

DASHBOARDS = {
    "Home Overview": [
        "KPI: OPD Visits (Total)", "KPI: Appointments (Total)", "KPI: Appointment No-Show Rate",
        "KPI: IPD Admissions (Total)", "KPI: IPD Average Length of Stay", "KPI: Referrals Out (Total)",
        "OPD Visits by Hour of Day", "OPD Visits per Day (Trend)", "OPD Patient Mix by Payor",
    ],
    "ICD-10 Search": [
        "KPI: Distinct ICD-10 Codes (OPD)", "KPI: Patients Served (Distinct HN)",
        "KPI: Total OPD Visits (with diagnosis)", "KPI: Most Frequent Diagnosis",
        "Top 20 ICD-10 Codes (Visits vs. Patients)", "Top 5 Diagnoses Share (vs. All Others)",
        "Top 10 Diagnoses (Ranked Table)",
    ],
    "OPD Waiting Time": [
        "KPI: Avg Screening Wait (min)", "KPI: Avg History-Taking Wait (min)", "KPI: Avg Wait for Doctor (min)",
        "KPI: Avg Consultation Duration (min)", "KPI: Avg Wait for Medicine (min)", "KPI: Avg Wait for Billing (min)",
        "KPI: Avg Total Visit Duration (min)", "Daily Waiting Time Trend (All Stages)", "12-Month Waiting Time Summary",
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
    "Daily Waiting Time Trend (All Stages)": {
        "graph.dimensions": ["visit_date"],
        "graph.metrics": [
            "screening_wait_min", "history_taking_wait_min", "doctor_wait_min",
            "consultation_min", "billing_wait_min", "pharmacy_wait_min", "total_wait_min",
        ],
    },
}


def create_question(session: str, db_id: int, name: str, display: str, sql: str, description: str) -> int:
    payload = {
        "name": name,
        "description": description,
        "dataset_query": {"type": "native", "native": {"query": sql}, "database": db_id},
        "display": display,
        "visualization_settings": VIZ_SETTINGS.get(name, {}),
        "collection_id": None,
    }
    result = api("POST", "/api/card", payload, session=session)
    log(f"created question: {name}")
    return result["id"]


def create_dashboard(session: str, name: str, card_ids: list[int]) -> int:
    result = api("POST", "/api/dashboard", {"name": name}, session=session)
    dashboard_id = result["id"]
    log(f"created dashboard: {name}")

    dashcards = []
    row = 0
    for i, card_id in enumerate(card_ids):
        col = (i % 2) * 12
        if i % 2 == 0 and i > 0:
            row += 8
        dashcards.append({
            "id": -(i + 1),
            "card_id": card_id,
            "row": row,
            "col": col,
            "size_x": 12,
            "size_y": 8,
        })
    api("PUT", f"/api/dashboard/{dashboard_id}", {"dashcards": dashcards}, session=session)
    return dashboard_id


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

    for dashboard_name, question_names in DASHBOARDS.items():
        card_ids = [card_ids_by_name[q] for q in question_names if q in card_ids_by_name]
        create_dashboard(session, dashboard_name, card_ids)

    log("done -- open http://localhost:3000 and sign in as the admin user to see the dashboards")


if __name__ == "__main__":
    main()
