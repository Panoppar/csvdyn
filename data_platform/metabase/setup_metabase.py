"""Scripted Metabase setup: completes first-run setup (admin user + the
gold MySQL connection), then creates one SQL question per gold table
and groups them into four dashboards.

Uses only the Python standard library (urllib) against Metabase's own
REST API -- no browser automation, no extra dependencies. Safe to
re-run: it skips first-run setup if already done, and looks up
existing databases/questions/dashboards by name before creating new
ones, so a second run updates in place rather than duplicating.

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
    while time.time() < deadline:
        meta = api("GET", f"/api/database/{db_id}/metadata", session=session)
        tables = {t["name"]: t["id"] for t in meta.get("tables", [])}
        if len(tables) >= expected_count:
            return tables
        time.sleep(3)
    raise RuntimeError(f"only found {len(tables)} tables after {timeout_s}s, expected {expected_count}")


# (table_name, question_name, display_type, sql, description)
QUESTIONS = [
    (
        "daily_opd_summary", "OPD Visits per Day", "line",
        "SELECT visit_date, visit_count FROM gold.daily_opd_summary ORDER BY visit_date",
        "Daily outpatient visit volume across the whole dataset.",
    ),
    (
        "daily_opd_summary", "OPD Average Wait Times (minutes)", "line",
        "SELECT visit_date, avg_wait_for_doctor_min, avg_wait_for_billing_min, avg_wait_for_pharmacy_min "
        "FROM gold.daily_opd_summary ORDER BY visit_date",
        "Average time patients waited at each stage of an OPD visit, by day.",
    ),
    (
        "opd_diagnosis_frequency", "Top OPD Diagnoses", "bar",
        "SELECT problem, total_visits FROM gold.opd_diagnosis_frequency ORDER BY `rank` LIMIT 15",
        "Most frequent outpatient diagnoses, from the hospital's own pre-aggregated report.",
    ),
    (
        "monthly_opd_visits_by_diagnosis", "Monthly OPD Visits by ICD-10 Code", "area",
        "SELECT month, icd10, visit_count FROM gold.monthly_opd_visits_by_diagnosis ORDER BY month",
        "Monthly trend of OPD visit counts per ICD-10 code.",
    ),
    (
        "appointment_noshow_rate", "Appointment No-Show Rate by Month", "line",
        "SELECT month, total_appointments, noshow_count, noshow_rate_pct "
        "FROM gold.appointment_noshow_rate ORDER BY month",
        "Share of scheduled appointments where the patient did not show up.",
    ),
    (
        "ipd_daily_census", "IPD Admissions per Day", "line",
        "SELECT admit_date, admission_count, avg_los_days FROM gold.ipd_daily_census ORDER BY admit_date",
        "Daily inpatient admission volume and average length of stay.",
    ),
    (
        "ipd_diagnosis_frequency", "Top IPD Diagnoses", "bar",
        "SELECT problem, total_admissions FROM gold.ipd_diagnosis_frequency ORDER BY `rank` LIMIT 10",
        "Most frequent inpatient admission diagnoses.",
    ),
    (
        "ipd_payor_summary", "IPD Admissions and Charges by Payor", "bar",
        "SELECT payor, admission_count, avg_los_days, total_charges, total_outstanding_balance "
        "FROM gold.ipd_payor_summary ORDER BY admission_count DESC",
        "Inpatient volume, average stay, and financials broken down by payor scheme.",
    ),
    (
        "discharge_outcome_summary", "Discharge Outcomes", "pie",
        "SELECT medical_dc, discharge_count, pct_of_discharges FROM gold.discharge_outcome_summary "
        "ORDER BY discharge_count DESC",
        "Clinical outcome at discharge (recovered / improved / referred / deceased).",
    ),
    (
        "referral_summary", "Referrals Out by Category and Month", "bar",
        "SELECT month, refer_category, referral_count FROM gold.referral_summary ORDER BY month",
        "Visits referred to another facility, by urgency category.",
    ),
    (
        "revisit_summary", "Unplanned Revisits (48hr / 72hr)", "bar",
        "SELECT month, revisit_kind, revisit_count FROM gold.revisit_summary ORDER BY month",
        "OPD revisits within 48 or 72 hours of a prior visit -- a care-quality indicator.",
    ),
    (
        "readmit_summary", "Unplanned Readmissions (24hr / 28day)", "bar",
        "SELECT month, readmit_kind, readmit_count FROM gold.readmit_summary ORDER BY month",
        "Inpatient readmissions within 24 hours or 28 days of a prior discharge.",
    ),
    (
        "drug_dispense_summary", "Top Dispensed Drugs by Quantity", "bar",
        "SELECT drug_name, total_quantity, total_value, total_cost FROM gold.drug_dispense_summary "
        "ORDER BY total_quantity DESC LIMIT 15",
        "Drug dispensing volume and value/cost -- no date or patient dimension exists in this source file.",
    ),
]

DASHBOARDS = {
    "OPD Overview": ["OPD Visits per Day", "OPD Average Wait Times (minutes)", "Top OPD Diagnoses",
                      "Monthly OPD Visits by ICD-10 Code", "Appointment No-Show Rate by Month"],
    "IPD Overview": ["IPD Admissions per Day", "Top IPD Diagnoses", "IPD Admissions and Charges by Payor",
                      "Discharge Outcomes"],
    "Quality Indicators": ["Referrals Out by Category and Month", "Unplanned Revisits (48hr / 72hr)",
                             "Unplanned Readmissions (24hr / 28day)"],
    "Pharmacy": ["Top Dispensed Drugs by Quantity"],
}


def find_card_by_name(session: str, name: str) -> int | None:
    for card in api("GET", "/api/card", session=session):
        if card["name"] == name:
            return card["id"]
    return None


def create_or_update_question(session: str, db_id: int, table_name: str, name: str, display: str, sql: str, description: str) -> int:
    payload = {
        "name": name,
        "description": description,
        "dataset_query": {"type": "native", "native": {"query": sql}, "database": db_id},
        "display": display,
        "visualization_settings": {},
        "collection_id": None,
    }
    existing_id = find_card_by_name(session, name)
    if existing_id:
        api("PUT", f"/api/card/{existing_id}", payload, session=session)
        log(f"updated question: {name}")
        return existing_id
    result = api("POST", "/api/card", payload, session=session)
    log(f"created question: {name}")
    return result["id"]


def find_dashboard_by_name(session: str, name: str) -> int | None:
    for dash in api("GET", "/api/dashboard", session=session):
        if dash["name"] == name:
            return dash["id"]
    return None


def create_or_replace_dashboard(session: str, name: str, card_ids: list[int]) -> int:
    existing_id = find_dashboard_by_name(session, name)
    if existing_id is None:
        result = api("POST", "/api/dashboard", {"name": name}, session=session)
        existing_id = result["id"]
        log(f"created dashboard: {name}")
    else:
        log(f"updating dashboard: {name}")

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
    api("PUT", f"/api/dashboard/{existing_id}", {"dashcards": dashcards}, session=session)
    return existing_id


def main() -> None:
    session = get_session()
    log("authenticated")

    db_id = find_or_create_gold_database(session)
    log(f"gold database id = {db_id}")

    tables = wait_for_tables(session, db_id, expected_count=12)
    log(f"found {len(tables)} tables in gold: {sorted(tables)}")

    card_ids_by_name: dict[str, int] = {}
    for table_name, question_name, display, sql, description in QUESTIONS:
        if table_name not in tables:
            log(f"WARNING: table {table_name!r} not found, skipping question {question_name!r}")
            continue
        card_ids_by_name[question_name] = create_or_update_question(
            session, db_id, table_name, question_name, display, sql, description
        )

    for dashboard_name, question_names in DASHBOARDS.items():
        card_ids = [card_ids_by_name[q] for q in question_names if q in card_ids_by_name]
        create_or_replace_dashboard(session, dashboard_name, card_ids)

    log("done -- open http://localhost:3000 and sign in as the admin user to see the dashboards")


if __name__ == "__main__":
    main()
