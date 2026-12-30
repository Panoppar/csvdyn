"""Scripted Metabase setup: completes first-run setup (admin user + the
gold MySQL connection), deletes every existing question and dashboard,
then rebuilds this project's current dashboard set from QUESTIONS/
DASHBOARDS below. The original three dashboards this script started
from ("Home Overview", "ICD-10 Search", "OPD Waiting Time", modeled on
a reference hospital dashboard's layout) have since been deleted in
the Metabase GUI and are no longer rebuilt -- the live set as of this
capture is "Dashboard OPD" (a tabbed dashboard; see DASHBOARDS) and
"รายงานรายเดือน". Some questions those deleted dashboards created
remain as orphaned-but-still-live cards (not on any dashboard) because
the person's instruction to prune cards was scoped to ones living
outside the "Cards" collection, not to every unused card -- see the
"Orphaned since..." comment in QUESTIONS. Every question this script
creates is filed into a top-level "Cards" collection (see
ensure_cards_collection) rather than root, matching a later org-wide
reshuffle the person did by hand in the GUI, moving every existing
card there.

A fourth dashboard shown in the original reference ("Fund Transfer /
claim data") was never built: no file type or gold table in this
project covers fund transfers/insurance claims, and reproducing it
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
import re
import secrets
import string
import subprocess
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
STAFF_EMAIL = os.environ.get("METABASE_STAFF_EMAIL", "staff@csvdyn.local")
GOLD_DB_NAME = "gold"
EXPECTED_GOLD_TABLES = 29  # +calendar, +revenue_by_payor_opd, +revenue_by_payor_ipd
HOMEPAGE_DASHBOARD_NAME = "Dashboard OPD"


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

# No default: this repository is public.
ADMIN_PASSWORD = os.environ.get("METABASE_ADMIN_PASSWORD") or _env_file.get("METABASE_ADMIN_PASSWORD")
if not ADMIN_PASSWORD or ADMIN_PASSWORD.startswith("changeme"):
    sys.exit("METABASE_ADMIN_PASSWORD not set (checked env and ../.env). On a new install choose one; "
             "on an existing install use the admin account's current password.")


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
    def delete(path: str) -> None:
        try:
            api("DELETE", path, session=session)
        except RuntimeError as e:
            # A new install ships sample content, where deleting one card
            # also removes others further down the list.
            if "HTTP 404" not in str(e):
                raise

    cards = api("GET", "/api/card", session=session)
    for card in cards:
        delete(f"/api/card/{card['id']}")
    log(f"deleted {len(cards)} existing question(s)")

    dashboards = api("GET", "/api/dashboard", session=session)
    for dash in dashboards:
        delete(f"/api/dashboard/{dash['id']}")
    log(f"deleted {len(dashboards)} existing dashboard(s)")


_cards_collection_id_cache: int | None = None


def ensure_cards_collection(session: str) -> int:
    """All questions this script creates live in a top-level "Cards"
    collection (not root), matching an org-wide reshuffle the person did
    by hand in the GUI after this script had already been creating
    cards at root -- mirrored back here so a rebuild doesn't scatter
    everything back to root and undo that. Looked up by name/location at
    runtime rather than hardcoded, same reasoning as get_field_id: the
    collection's numeric id isn't stable across machines/rebuilds.
    """
    global _cards_collection_id_cache
    if _cards_collection_id_cache is not None:
        return _cards_collection_id_cache
    collections = api("GET", "/api/collection", session=session)
    for c in collections:
        if c.get("name") == "Cards" and c.get("location") == "/" and not c.get("personal_owner_id"):
            _cards_collection_id_cache = c["id"]
            return c["id"]
    created = api("POST", "/api/collection", {"name": "Cards", "color": "#509EE3"}, session=session)
    _cards_collection_id_cache = created["id"]
    log("created collection: Cards")
    return created["id"]


def _generate_password() -> str:
    alphabet = string.ascii_letters + string.digits
    return "Opd-" + "".join(secrets.choice(alphabet) for _ in range(14)) + "!1"


def _recover_reset_token_from_logs(user_id: int) -> str | None:
    """Metabase's password-reset flow is email-only: POST /api/session/
    forgot_password always replies 204 with no body (so the API can
    never confirm or deny an account exists), and nothing short of
    actually receiving the email reveals the reset token -- *except*
    that Metabase also logs the full one-time reset URL
    (http://.../auth/reset_password/<user-id>_<token>) to its own
    stdout/container log on every call, specifically so a self-hosted
    instance with no SMTP configured (true for this stack -- see
    docker-compose.yml, no MB_EMAIL_* vars set) still lets an admin who
    can read that log set a new user's password without ever touching
    email. This reads it back via `docker compose logs metabase`, run
    from this file's parent directory (data_platform/, where the
    compose project lives) -- the exact manual step documented in
    scratch notes from the live investigation that first found this.
    """
    compose_dir = Path(__file__).resolve().parent.parent
    try:
        result = subprocess.run(
            ["docker", "compose", "logs", "metabase"],
            cwd=compose_dir, capture_output=True, text=True, timeout=30,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    pattern = re.compile(rf"auth/reset_password/({re.escape(str(user_id))}_[0-9a-f-]+)")
    matches = pattern.findall(result.stdout)
    return matches[-1] if matches else None


def ensure_staff_user(session: str) -> str | None:
    """Creates a non-admin 'OPD Staff' viewer account (STAFF_EMAIL, "All
    Users" group only -- never superuser) if one doesn't already exist.
    Returns the newly-generated plaintext password so main() can print
    it once, or None if the account already existed (re-running this
    script never resets an existing account's password).
    """
    existing = api("GET", "/api/user?query=" + urllib.parse.quote(STAFF_EMAIL), session=session)
    for u in existing.get("data", []):
        if u.get("email") == STAFF_EMAIL:
            log(f"staff user {STAFF_EMAIL} already exists (id={u['id']}) -- leaving its password alone")
            return None

    created = api(
        "POST", "/api/user",
        {"first_name": "OPD", "last_name": "Staff", "email": STAFF_EMAIL,
         "user_group_memberships": [{"id": 1}]},
        session=session,
    )
    user_id = created["id"]
    log(f"created staff user {STAFF_EMAIL} (id={user_id})")

    # Triggers Metabase's email-reset flow (204, no body -- see
    # _recover_reset_token_from_logs), then reads the token back out of
    # the container's own log instead of out of an email that was never
    # sent, and uses it to set the real password in one extra API call.
    # On a new install the first token can be rejected, so ask again.
    password = _generate_password()
    old_token = None
    for attempt in range(3):
        api("POST", "/api/session/forgot_password", {"email": STAFF_EMAIL})
        token = None
        for _ in range(10):
            token = _recover_reset_token_from_logs(user_id)
            if token and token != old_token:
                break
            time.sleep(1)
        if not token or token == old_token:
            break
        try:
            api("POST", "/api/session/reset_password", {"token": token, "password": password})
        except RuntimeError as e:
            if "Invalid reset token" not in str(e):
                raise
            log(f"reset token rejected (attempt {attempt + 1})")
            old_token = token
            time.sleep(3)
            continue
        log(f"set initial password for {STAFF_EMAIL}")
        return password

    log(f"WARNING: could not set a password for {STAFF_EMAIL} -- the account exists but has no "
        f"usable password. Set one manually: Admin > People > (user) > Reset Password.")
    return None


def set_instance_homepage(session: str, dashboard_id: int) -> None:
    """Points this Metabase instance's landing page at `dashboard_id`.
    Metabase (OSS, v0.52) has NO per-user default landing page -- only
    one instance-wide "custom homepage" setting (Admin > Settings >
    General), which is what this sets. Every user who can see that
    dashboard (including admins) lands there after login; there is no
    narrower "just this one user" equivalent to fall back to.
    """
    api("PUT", "/api/setting/custom-homepage-dashboard", {"value": dashboard_id}, session=session)
    api("PUT", "/api/setting/custom-homepage", {"value": True}, session=session)
    log(f"set instance homepage -> dashboard {dashboard_id} ({HOMEPAGE_DASHBOARD_NAME})")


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

# Gold is a star-style model: dim_/bridge_ reference tables, row-level
# fact_ tables, and a few agg_ tables (pipeline/sql/gold/). Cards read facts
# unless an agg_ table already holds exactly what they show.


def _median_scalar_sql(column: str, table: str, filter_lines: str) -> str:
    """A single overall median (not MySQL-native -- there's no MEDIAN()/
    PERCENTILE_CONT() aggregate in MySQL 8.4) of one column, honoring
    the same optional [[AND ...]] filter tags every other scalar card
    here uses. Standard manual-median technique: number the filtered
    rows in value order, then average the middle row (odd count) or the
    middle two (even count) -- COALESCE(...,0) for the same
    all-filtered-out-is-0-not-null reason as every other scalar card."""
    return (
        "WITH ranked AS (\n"
        f"    SELECT {column} AS val,\n"
        f"        ROW_NUMBER() OVER (ORDER BY {column}) AS rn,\n"
        "        COUNT(*) OVER () AS cnt\n"
        f"    FROM {table}\n"
        f"    WHERE {column} IS NOT NULL\n"
        f"    {filter_lines}\n"
        ")\n"
        "SELECT COALESCE(ROUND(AVG(val), 1), 0) AS median_min\n"
        "FROM ranked\n"
        "WHERE rn IN (FLOOR((cnt + 1) / 2), CEIL((cnt + 1) / 2))"
    )


def _median_grouped_sql(
    group_expr: str, group_alias: str, columns: list[tuple[str, str]],
    where_lines: str, order_by: str | None = None, limit: str | None = None,
) -> str:
    """Per-group median (not avg) of several columns at once, one row
    per distinct `group_expr` value -- same manual-median technique as
    _median_scalar_sql, just windowed PARTITION BY the group instead of
    over the whole result. Each column gets its own ROW_NUMBER/COUNT
    window (ranked independently, since a row's rank for one column's
    median is unrelated to its rank for another's), so this scales to
    any number of columns in one pass over the table. PARTITION BY
    repeats the raw `group_expr`, not the `grp` alias defined in the
    same SELECT list -- MySQL rejects a window clause referencing a
    same-level SELECT alias ("Unknown column ... in 'window partition
    by'"), confirmed against a live MySQL 8.4 before this was fixed."""
    window_cols = ",\n".join(
        f"        {col},\n"
        f"        ROW_NUMBER() OVER (PARTITION BY {group_expr} ORDER BY {col}) AS rn_{alias},\n"
        f"        COUNT({col}) OVER (PARTITION BY {group_expr}) AS cnt_{alias}"
        for col, alias in columns
    )
    agg_cols = ",\n".join(
        f"    ROUND(AVG(CASE WHEN rn_{alias} IN (FLOOR((cnt_{alias} + 1) / 2), CEIL((cnt_{alias} + 1) / 2)) "
        f"THEN {col} END), 1) AS {alias}"
        for col, alias in columns
    )
    sql = (
        "WITH ranked AS (\n"
        f"    SELECT {group_expr} AS grp,\n"
        f"{window_cols}\n"
        "    FROM gold.fact_opd_waiting_time\n"
        "    WHERE 1=1\n"
        f"    {where_lines}\n"
        ")\n"
        f"SELECT grp AS `{group_alias}`,\n"
        f"{agg_cols}\n"
        "FROM ranked\n"
        "GROUP BY grp"
    )
    if order_by:
        sql += f"\nORDER BY {order_by}"
    if limit:
        sql += f"\nLIMIT {limit}"
    return sql


WAIT_STAGE_COLUMNS = [
    ("screening_wait_min", "screening_wait_min"),
    ("history_taking_wait_min", "history_taking_wait_min"),
    ("doctor_wait_min", "doctor_wait_min"),
    ("consultation_min", "consultation_min"),
    ("billing_wait_min", "billing_wait_min"),
    ("pharmacy_wait_min", "pharmacy_wait_min"),
    ("total_wait_min", "total_wait_min"),
]

# (table_name, question_name, display_type, sql, description)
QUESTIONS = [
    (
        # Originally built filterable (ปีงบประมาณ/กรองระหว่างวัน) in
        # build_opd_filterable_questions(), then explicitly reverted to
        # a fixed CURDATE()-relative window: a single-day filter value
        # (the shared filter's own default) made this trend chart
        # degenerate to one point, not useful for a "trend". No longer
        # needs a field-id lookup, so it moved back to this static list.
        "agg_opd_visit_daily", "แนวโน้มผู้ป่วยนอกรายวัน", "line",
        "SELECT `date`, CAST(SUM(visit_count) AS SIGNED) AS visit_count FROM gold.agg_opd_visit_daily "
        "WHERE `date` >= DATE_SUB(CURDATE(), INTERVAL 6 DAY) AND `date` <= CURDATE() "
        "GROUP BY `date` ORDER BY `date`",
        "Daily OPD visit volume for the last 7 days only (CURDATE()-relative -- a rolling window, not "
        "filterable by ปีงบประมาณ/กรองระหว่างวัน by explicit request).",
    ),
    (
        # Same story as "แนวโน้มผู้ป่วยนอกรายวัน" just above: built
        # filterable in build_opd_filterable_questions(), then
        # explicitly reverted to a fixed CURDATE()-relative window for
        # the same reason -- a single-day filter default made this
        # trend chart degenerate to one point.
        "fact_opd_waiting_time", "กราฟแสดงระยะเวลารอคอยรายวัน (นาที) แยกแต่ละขั้นตอน", "line",
        _median_grouped_sql(
            "visit_date", "visit_date", WAIT_STAGE_COLUMNS,
            "AND DATE(visit_date) >= DATE_SUB(CURDATE(), INTERVAL 6 DAY)\n    AND DATE(visit_date) <= CURDATE()",
            order_by="visit_date",
        ),
        "All six wait stages plus the total, median per day (not average -- MySQL has no MEDIAN()/"
        "PERCENTILE_CONT(), so this ranks and picks the middle value(s) per day instead), for the last 7 "
        "days only (CURDATE()-relative -- a rolling window, not filterable by ปีงบประมาณ/กรองระหว่างวัน by "
        "explicit request).",
    ),
    # --- Orphaned since "OPD POV" was deleted (not archived in Metabase
    # itself -- it just isn't on any dashboard right now) ----------------
    (
        "fact_opd_visit", "OPD: Age Distribution", "bar",
        "SELECT age, COUNT(*) AS visit_count FROM gold.fact_opd_visit "
        "WHERE age IS NOT NULL AND age != '' GROUP BY age ORDER BY age",
        "OPD visit count per age band. String ordering matches chronological order here because every band "
        "is zero-padded two digits (00-04, 05-09, ..., 60+).",
    ),
]

# The 13 "โรคติดต่ออันตราย" (dangerous communicable diseases, Communicable
# Disease Act B.E. 2558) in the same order as their disease_id (1-13) in
# pipeline/sql/gold/04_dim_dangerous_disease.sql -- kept here too so
# the 13 trend cards (and their dashboard layout below) can be generated
# in a loop instead of by hand. Referenced directly inside the DASHBOARDS
# literal below, so it must be defined before DASHBOARDS, not alongside
# the rest of build_disease_surveillance_questions() further down.
# name_th must match gold.dim_dangerous_disease.name_th exactly
# (pipeline/sql/gold/04_dim_dangerous_disease.sql) -- it's what the
# card titles/dashboard labels show; name_en is kept only for the SQL
# comment text, not shown anywhere in the UI.
DANGEROUS_DISEASES_13 = [
    (1, "Plague", "กาฬโรค"),
    (2, "Smallpox", "ไข้ทรพิษ"),
    (3, "Crimean-Congo Hemorrhagic Fever", "ไข้เลือดออกไครเมียนคองโก"),
    (4, "West Nile Fever", "ไข้เวสต์ไนล์"),
    (5, "Yellow Fever", "ไข้เหลือง"),
    (6, "Lassa Fever", "โรคไข้ลัสซา"),
    (7, "Nipah Virus Disease", "โรคติดเชื้อไวรัสนิปาห์"),
    (8, "Marburg Virus Disease", "โรคติดเชื้อไวรัสมาร์บวร์ก"),
    (9, "Ebola Virus Disease", "โรคติดเชื้อไวรัสอีโบลา"),
    (10, "Hendra Virus Disease", "โรคติดเชื้อไวรัสเฮนดรา"),
    (11, "Severe Acute Respiratory Syndrome (SARS)", "โรคทางเดินหายใจเฉียบพลันรุนแรง (ซาร์ส)"),
    (12, "Middle East Respiratory Syndrome (MERS)", "โรคทางเดินหายใจตะวันออกกลาง (เมอร์ส)"),
    (13, "Extensively Drug-Resistant TB (XDR-TB)", "วัณโรคดื้อยาหลายขนานชนิดรุนแรงมาก"),
]

DASHBOARDS = {
    "IPD Dashboard": {
        "ภาพรวม": [
            ("ผู้ป่วยในรวม (IPD)", 0, 0, 3, 3),
            ("ผู้ป่วยรับใหม่ (IPD)", 0, 3, 3, 3),
            ("ผู้ป่วยจำหน่าย (IPD)", 0, 6, 3, 3),
            ("อัตราครองเตียง % (IPD)", 0, 9, 4, 3),
            ("วันนอนเฉลี่ย (IPD)", 0, 13, 3, 3),
            ("อัตรากลับมานอนซ้ำใน 24 ชม. % (IPD)", 0, 16, 4, 3),
            ("รายได้รวมเดือนล่าสุด (IPD)", 0, 20, 4, 3),
            ("แนวโน้มผู้ป่วยรับใหม่และจำหน่าย (12 เดือน)", 3, 0, 24, 9),
        ],
        "เตียงและวันนอน": [
            ("อัตราครองเตียงรายเดือน % (IPD)", 0, 0, 24, 7),
            ("ช่วงจำนวนวันนอน (IPD)", 7, 0, 12, 8),
            ("วันนอนเฉลี่ยแยกตามโรค (IPD)", 7, 12, 12, 8),
        ],
        "ลักษณะผู้เข้ารับบริการ": [
            ("ผู้ป่วยในตามกลุ่มอายุ (IPD)", 0, 0, 16, 7),
            ("ผู้ป่วยในตามเพศ (IPD)", 0, 16, 8, 7),
            ("ผู้ป่วยในตามสิทธิการรักษา (IPD)", 7, 0, 16, 8),
            ("ผู้ป่วยในตามสัญชาติ (IPD)", 7, 16, 8, 8),
            ("10 อันดับโรคผู้ป่วยใน (IPD)", 15, 0, 24, 8),
        ],
        "คุณภาพและผลการรักษา": [
            ("อัตรากลับมานอนซ้ำใน 24 ชม. % (IPD)", 0, 0, 6, 3),
            ("อัตรากลับมานอนซ้ำใน 28 วัน % (IPD)", 0, 6, 6, 3),
            ("สถานะการจำหน่าย (IPD)", 3, 0, 8, 8),
            ("สถานะการจำหน่ายรายเดือน (IPD)", 3, 8, 16, 8),
            ("แนวโน้มกลับมานอนซ้ำรายเดือน (IPD)", 11, 0, 24, 7),
        ],
        "รายได้": [
            ("รายได้รวมเดือนล่าสุด (IPD)", 0, 0, 12, 3),
            ("จำนวนผู้ป่วยรวมเดือนล่าสุด (IPD)", 0, 12, 12, 3),
            ("แนวโน้มรายได้รายเดือน IPD (12 เดือน)", 3, 0, 24, 7),
            ("รายได้ IPD แยกตามสิทธิการรักษา รายเดือน", 10, 0, 24, 8),
            ("อันดับสิทธิการรักษาตามรายได้ IPD (เดือนนี้เทียบเดือนก่อน)", 18, 0, 24, 9),
        ],
    },
    # New dashboard built in the GUI, reusing the same two month-
    # filterable rank cards that used to also live on the now-deleted
    # "ICD-10 Search" dashboard -- its own shared Month filter ("เดือน")
    # is wired in main(). Rebuilt into a near-replica of a real reference
    # hospital's monthly PDF report (see build_monthly_report_questions()
    # for exactly what is and isn't buildable, and why), then rearranged
    # again in the GUI into this 2-column layout: the 4 ICD-10 cards
    # renamed to Thai (see ICD10_RANK_*_NAME below) and reordered into
    # by-month/last-3-months pairs per OPD/IPD, the payor summary pair,
    # then 2 cards reused from "Dashboard OPD" (same card ids, now also
    # placed here). The student-visits and referral-rate pairs from
    # build_monthly_report_questions() were removed from this layout
    # (not deleted -- they're still live, just orphaned, same as other
    # unplaced cards elsewhere in this file). Both เดือน and ปีงบประมาณ
    # are wired in main() via wire_shared_month_filter() and
    # wire_monthly_report_filters().
    "รายงานรายเดือน": [
        ("10 อันดับโรคผู้ป่วยนอกรายเดือน", 0, 0, 12, 7),
        ("10 อันดับโรคผู้ป่วยนอกย้อนหลัง 3 เดือน", 0, 12, 12, 7),
        ("10 อันดับโรคผู้ป่วยในรายเดือน", 7, 0, 12, 7),
        ("10 อันดับโรคผู้ป่วยในย้อนหลัง 3 เดือน", 7, 12, 12, 7),
        ("สรุปการให้บริการแยกตามสิทธิการรักษา (รายเดือน)", 14, 0, 12, 10),
        ("สรุปการให้บริการแยกตามสิทธิการรักษา (ย้อนหลัง 3 เดือน)", 14, 12, 12, 10),
        ("กราฟแสดงระยะเวลารอคอยรายวัน (นาที) แยกแต่ละขั้นตอน", 24, 0, 12, 6),
        ("สถิติจำนวนผู้เข้ารับบริการ OPD รายชั่วโมง (ลงทะเบียน)", 24, 12, 12, 6),
    ],
    # Built in the GUI with Metabase's dashboard-tabs feature, 4 tabs.
    # A dict value here (tab name -> item list, each list using the
    # same two item shapes as a flat dashboard) signals a tabbed
    # dashboard to create_dashboard() -- see there. OPD-only by explicit
    # requirement -- nothing here reads fact_ipd_admission or
    # fact_ipd_discharge (both IPD-side).
    #
    # Every card in every tab except "เวลารอคอย" (and two named
    # exceptions within it) is wired to the two shared filters
    # ปีงบประมาณ/กรองระหว่างวัน -- see wire_opd_filters(), called from
    # main() right after this dashboard is built. Those cards are
    # created dynamically in build_opd_filterable_questions() (not in
    # the static QUESTIONS list above) because each needs a live
    # field-id lookup for its Field Filter tag, same reason the
    # ICD10_RANK_* questions aren't in QUESTIONS either.
    "Dashboard OPD": {
        # Rearranged in the GUI after the initial build: all 6 KPI
        # scalars compacted into one row, pie and daily trend now
        # full-width below. Rearranged again after adding the "รายได้"
        # KPI reuse -- the person fit all 7 scalars into one row at
        # uneven widths (3/4/3/3/3/3/5) instead of pushing it to its
        # own row -- captured here with the exact layout.
        "ภาพรวม": [
            ("ผู้ป่วยนอกรวม (เคส)", 0, 0, 3, 2),
            ("ผู้ป่วยที่ได้รับบริการ (ไม่ซ้ำ)", 0, 3, 4, 2),
            ("ผู้ป่วยนัดหมายทั้งหมด", 0, 7, 3, 2),
            ("อัตราการขาดนัด %", 0, 10, 3, 2),
            ("การส่งต่อผู้ป่วยรวม (ครั้ง)", 0, 13, 3, 2),
            ("เวลารอคอย ME (นาที)", 0, 16, 3, 2),
            # Reused card id from the "รายได้" tab below (same pattern
            # as "รายงานรายเดือน" reusing 2 cards from this dashboard,
            # see its own comment) -- one glance at revenue without
            # needing to switch tabs.
            ("รายได้รวมเดือนล่าสุด (OPD)", 0, 19, 5, 2),
            ("สัดส่วนผู้ป่วยนอกตามสิทธิการรักษา", 2, 0, 24, 7),
            ("แนวโน้มผู้ป่วยนอกรายวัน", 9, 0, 24, 8),
            # Briefly held "ICD-10 Rank - OPD (by Month)" (the same card
            # also shown on "รายงานรายเดือน", left unwired here) -- the
            # person replaced it in the GUI with this dedicated card,
            # which does respond to both shared filters.
            ("10 อันดับโรคผู้ป่วยนอก", 17, 0, 24, 9),
        ],
        # The old standalone "เวลารอคอย" dashboard's content, moved
        # here verbatim with its exact captured layout --
        # "เวลารอคอย ME (นาที)" is the same card id also shown on
        # "ภาพรวม" above, not a copy. The daily chart went through a
        # full cycle: fixed window -> both filters -> fixed window
        # again (see its QUESTIONS entry above) -- a single-day filter
        # default made it a degenerate one-point "trend", same reason
        # แนวโน้มผู้ป่วยนอกรายวัน on "ภาพรวม" was reverted. 12-month
        # summary is ปีงบประมาณ-only now too -- every monthly/daily
        # trend card on this whole dashboard ended up either fixed-
        # window or fiscal-year-only; only scalars and categorical
        # breakdowns (pies/bars) still use both shared filters.
        # Every scalar on this tab was renamed in the GUI from its
        # original English "KPI: Median ..." / "เวลารอคอยมัธยฐาน" /
        # "12-Month Waiting Time Summary" label to a short Thai
        # "... ME (นาที)" form -- captured here at the single source
        # of truth (the make() calls above) so a rebuild doesn't
        # silently revert the rename.
        "เวลารอคอย": [
            ("เวลารอคอย ME (นาที)", 0, 0, 24, 2),
            ("รอคัดกรอง ME (นาที)", 2, 0, 4, 3),
            ("รอซักประวัติ ME (นาที)", 2, 4, 4, 3),
            ("รอพบแพทย์ ME (นาที)", 2, 8, 4, 3),
            ("ระยะเวลาตรวจรักษา ME (นาที)", 2, 12, 4, 3),
            ("รอชำระเงิน ME (นาที)", 2, 16, 4, 3),
            ("รอยา ME (นาที)", 2, 20, 4, 3),
            ("กราฟแสดงระยะเวลารอคอยรายวัน (นาที) แยกแต่ละขั้นตอน", 5, 0, 24, 8),
            ("สรุปเวลารอย้อนหลัง 12 เดือน (นาที)", 13, 0, 24, 10),
        ],
        # New tab -- OPD patient-flow cards (appointment funnel, hourly
        # arrival pattern, referral destinations, monthly visit trend).
        "การไหลของผู้ป่วย": [
            ("สัดส่วนสถานะการนัดหมาย", 0, 0, 12, 8),
            ("อัตราการขาดนัดรายเดือน", 0, 12, 12, 8),
            ("สถิติจำนวนผู้เข้ารับบริการ OPD รายชั่วโมง (ลงทะเบียน)", 8, 0, 24, 8),
            ("สถานที่ที่ถูกส่งต่อบ่อยที่สุด", 16, 0, 12, 8),
            ("แนวโน้มผู้ป่วยนอกรายเดือน", 16, 12, 12, 8),
        ],
        # New tab -- OPD treatment-quality signals: revisit/readmit
        # counts and trend, referral urgency mix, referral cause mix,
        # emergency-referral rate trend. No IPD discharge-outcome/
        # mortality cards here -- this dashboard is OPD-only by
        # explicit requirement, and that data only exists for IPD.
        "คุณภาพการรักษา": [
            ("จำนวนผู้ป่วยกลับมารักษาซ้ำภายใน 48 ชม.", 0, 0, 12, 8),
            ("จำนวนผู้ป่วยกลับมารักษาซ้ำภายใน 72 ชม.", 0, 12, 12, 8),
            ("แนวโน้มผู้ป่วยกลับมารักษาซ้ำรายเดือน", 8, 0, 24, 8),
            ("สัดส่วนประเภทการส่งต่อ", 16, 0, 12, 8),
            ("สาเหตุการส่งต่อผู้ป่วย", 16, 12, 12, 8),
            ("แนวโน้มอัตราการส่งต่อฉุกเฉินรายเดือน", 24, 0, 24, 8),
        ],
        "ลักษณะผู้เข้ารับบริการ": [
            ("ผู้ป่วยที่ได้รับบริการ (ไม่ซ้ำ)", 0, 0, 6, 3),
            ("สัดส่วนผู้ป่วยใหม่ %", 0, 6, 6, 3),
            ("จำนวนครั้งเฉลี่ยต่อคน", 0, 12, 6, 3),
            ("สัดส่วนผู้สูงอายุ 60+ %", 0, 18, 6, 3),
            ("จำนวนผู้ป่วยตามกลุ่มอายุ", 3, 0, 12, 8),
            ("ความถี่การมารับบริการ", 3, 12, 12, 8),
            ("ผู้ป่วยใหม่และผู้ป่วยเก่ารายเดือน", 11, 0, 24, 8),
            ("สิทธิการรักษาแยกตามกลุ่มอายุ", 19, 0, 24, 9),
            ("5 อันดับโรคในแต่ละกลุ่มอายุ", 28, 0, 24, 12),
        ],
        # New tab -- revenuebypayoropd.csv (monthly snapshot, see
        # build_revenue_questions()). OPD-only by the same explicit
        # requirement as the rest of this dashboard: the IPD rows of gold.fact_revenue_by_payor
        # is built/ingested but deliberately has no card anywhere yet.
        "รายได้": [
            ("รายได้รวมเดือนล่าสุด (OPD)", 0, 0, 6, 4),
            ("จำนวนผู้ป่วยรวมเดือนล่าสุด (OPD)", 0, 6, 6, 4),
            ("แนวโน้มรายได้รายเดือน (12 เดือน)", 4, 0, 24, 8),
            ("รายได้แยกตามสิทธิการรักษา รายเดือน", 12, 0, 24, 9),
            ("อันดับสิทธิการรักษาตามรายได้ (เดือนนี้เทียบเดือนก่อน)", 21, 0, 24, 12),
        ],
    },
    # New dashboard: Thai 506 epidemiological surveillance report +
    # the 13 "โรคติดต่ออันตราย" dangerous communicable diseases. Cards
    # built in build_disease_surveillance_questions() (not the static
    # QUESTIONS list) since the trend chart needs a live field-id
    # lookup for its Field Filter, same reason as every other
    # dynamically-built card group in this file. ปีงบประมาณ wired in
    # main() via wire_disease_surveillance_filters() -- see there for
    # why only the trend chart (not the ranking table or the 13 trend
    # cards) responds to it.
    "เฝ้าระวังโรคติดต่อ": {
        "เฝ้าระวังโรค (506)": [
            ("แนวโน้มรายสัปดาห์แยกตามรหัส 506", 0, 0, 24, 10),
            ("อันดับโรคเฝ้าระวัง 506 (สัปดาห์นี้เทียบสัปดาห์ก่อน)", 10, 0, 24, 14),
        ],
        # The person removed the 3 structurally-always-0 cards (Nipah,
        # Hendra, XDR-TB -- no Thai ICD-10 code exists for any of them)
        # from this tab in the GUI and rearranged the remaining 10 into
        # a 2-row grid, then asked for a caveat note explaining the
        # removal; captured here as the exact layout + a virtual text
        # card. The 3 removed cards are still created by
        # build_disease_surveillance_questions() (same "orphaned, not
        # deleted" pattern as other unplaced cards in this file) -- just
        # not placed on this dashboard.
        "โรคติดต่ออันตราย 13 โรค": [
            ("แนวโน้ม: กาฬโรค", 0, 0, 4, 3),
            ("แนวโน้ม: ไข้ทรพิษ", 0, 4, 5, 3),
            ("แนวโน้ม: ไข้เลือดออกไครเมียนคองโก", 0, 9, 5, 3),
            ("แนวโน้ม: โรคทางเดินหายใจเฉียบพลันรุนแรง (ซาร์ส)", 0, 14, 5, 3),
            ("แนวโน้ม: ไข้เวสต์ไนล์", 0, 19, 5, 3),
            ("แนวโน้ม: ไข้เหลือง", 3, 0, 4, 3),
            ("แนวโน้ม: โรคไข้ลัสซา", 3, 4, 5, 3),
            ("แนวโน้ม: โรคติดเชื้อไวรัสมาร์บวร์ก", 3, 9, 5, 3),
            ("แนวโน้ม: โรคทางเดินหายใจตะวันออกกลาง (เมอร์ส)", 3, 14, 5, 3),
            ("แนวโน้ม: โรคติดเชื้อไวรัสอีโบลา", 3, 19, 5, 3),
            {
                "text": (
                    "**หมายเหตุ:** จาก 13 โรคติดต่ออันตรายตามกฎหมาย มี 3 โรค "
                    "(ไวรัสนิปาห์ ไวรัสเฮนดรา และวัณโรคดื้อยาหลายขนานชนิดรุนแรงมาก) "
                    "ที่ระบบรหัส ICD-10 ของไทยไม่มีรหัสกำกับโดยตรง จึงไม่แสดงในหน้านี้ "
                    "หากต้องการติดตาม 3 โรคนี้ ต้องใช้ข้อมูลจากแหล่งอื่น "
                    "(เช่น ผลตรวจทางห้องปฏิบัติการ) แยกต่างหาก"
                ),
                "row": 6, "col": 0, "size_x": 24, "size_y": 3,
            },
        ],
    },
}


# Explicit axis/dimension settings for charts whose result columns are
# too ambiguous for Metabase to auto-detect (e.g. two numeric columns
# like hour_of_day/visit_count) -- scalars and tables need none of this.
VIZ_SETTINGS: dict[str, dict] = {
    "สัดส่วนผู้ป่วยนอกตามสิทธิการรักษา": {"pie.dimension": "payor", "pie.metric": "visit_count"},
    "OPD: Age Distribution": {"graph.dimensions": ["age"], "graph.metrics": ["visit_count"]},
    "แนวโน้มผู้ป่วยนอกรายวัน": {"graph.dimensions": ["date"], "graph.metrics": ["visit_count"]},
    "สัดส่วนสถานะการนัดหมาย": {"pie.dimension": "status", "pie.metric": "appointment_count"},
    "อัตราการขาดนัดรายเดือน": {"graph.dimensions": ["month"], "graph.metrics": ["noshow_rate_pct"]},
    "สถานที่ที่ถูกส่งต่อบ่อยที่สุด": {"graph.dimensions": ["refer_to"], "graph.metrics": ["referral_count"]},
    "แนวโน้มผู้ป่วยนอกรายเดือน": {"graph.dimensions": ["month"], "graph.metrics": ["visit_count"]},
    "แนวโน้มผู้ป่วยกลับมารักษาซ้ำรายเดือน": {
        "graph.dimensions": ["month", "revisit_kind"], "graph.metrics": ["revisit_count"],
    },
    "สัดส่วนประเภทการส่งต่อ": {"pie.dimension": "refer_category", "pie.metric": "referral_count"},
    "สาเหตุการส่งต่อผู้ป่วย": {"pie.dimension": "cause", "pie.metric": "referral_count"},
    "แนวโน้มอัตราการส่งต่อฉุกเฉินรายเดือน": {"graph.dimensions": ["month"], "graph.metrics": ["emergency_rate_pct"]},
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
    "สถิติจำนวนผู้เข้ารับบริการ OPD รายชั่วโมง (ลงทะเบียน)": {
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
        "collection_id": ensure_cards_collection(session),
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


def _append_dashcards(
    dashcards: list, items: list, card_ids_by_name: dict[str, int], dashboard_tab_id: int | None = None
) -> None:
    """Appends dashcards for one tab's worth of `items` (or a whole
    flat/untabbed dashboard's, when `dashboard_tab_id` is None) onto the
    shared `dashcards` list -- shared so negative placeholder ids stay
    unique across every tab of one dashboard, not just within a tab.
    """
    auto_row = 0
    auto_i = 0
    for item in items:
        if isinstance(item, dict):
            # Virtual "text" dashcard -- no card_id, markdown body lives
            # in visualization_settings.text. Used for static notes
            # (e.g. the ICD-10-coverage caveat on "โรคติดต่ออันตราย 13
            # โรค") rather than a query result.
            dc = {
                "id": -(len(dashcards) + 1),
                "card_id": None,
                "row": item["row"],
                "col": item["col"],
                "size_x": item["size_x"],
                "size_y": item["size_y"],
                "visualization_settings": {
                    "virtual_card": {
                        "name": None, "display": "text", "visualization_settings": {},
                        "dataset_query": {}, "archived": False,
                    },
                    "text": item["text"],
                },
            }
            if dashboard_tab_id is not None:
                dc["dashboard_tab_id"] = dashboard_tab_id
            dashcards.append(dc)
            continue
        if isinstance(item, tuple):
            question_name, row, col, size_x, size_y = item
        else:
            question_name = item
            col = (auto_i % 2) * 12
            if auto_i % 2 == 0 and auto_i > 0:
                auto_row += 8
            row, size_x, size_y = auto_row, 12, 8
            auto_i += 1
        dc = {
            "id": -(len(dashcards) + 1),
            "card_id": card_ids_by_name[question_name],
            "row": row,
            "col": col,
            "size_x": size_x,
            "size_y": size_y,
        }
        if dashboard_tab_id is not None:
            dc["dashboard_tab_id"] = dashboard_tab_id
        dashcards.append(dc)


def create_dashboard(
    session: str, name: str, items: list | dict, card_ids_by_name: dict[str, int]
) -> int:
    """Each item in a flat `items` list is either a plain question-name
    string (gets an auto-computed two-column stacked position, the
    original simple behavior) or a (question_name, row, col, size_x,
    size_y) tuple for an exact captured layout -- used to faithfully
    reproduce a dashboard that was manually rearranged in the GUI
    (Metabase's 24-column grid).

    `items` can instead be a dict of {tab_name: item_list} to reproduce
    a dashboard built with Metabase's dashboard-tabs feature -- each
    tab's item_list uses the same two item shapes as the flat case.
    Metabase's dashboard-update API replaces a dashboard's ENTIRE tab
    set and dashcard set on every PUT, so tabs must be sent in the same
    call as their dashcards (new tabs use negative placeholder ids, the
    same convention as new dashcards).
    """
    result = api("POST", "/api/dashboard", {"name": name}, session=session)
    dashboard_id = result["id"]
    # Every dashboard is toggled to full width in the GUI (Metabase's default is fixed).
    api("PUT", f"/api/dashboard/{dashboard_id}", {"width": "full"}, session=session)
    log(f"created dashboard: {name}")

    dashcards: list = []
    if isinstance(items, dict):
        tabs = []
        for tab_i, (tab_name, tab_items) in enumerate(items.items()):
            tab_id = -(tab_i + 1)
            tabs.append({"id": tab_id, "name": tab_name, "dashboard_id": dashboard_id})
            _append_dashcards(dashcards, tab_items, card_ids_by_name, dashboard_tab_id=tab_id)
        api("PUT", f"/api/dashboard/{dashboard_id}", {"dashcards": dashcards, "tabs": tabs}, session=session)
    else:
        _append_dashcards(dashcards, items, card_ids_by_name)
        api("PUT", f"/api/dashboard/{dashboard_id}", {"dashcards": dashcards}, session=session)
    return dashboard_id


# ICD-10 ranking by month, for OPD and IPD, built from each one's own
# row-level gold table (not the hospital's pre-aggregated top-N
# reports, which have no date column at all). The Month filter is
# optional ([[AND ...]]) -- leave it blank to see the all-time ranking,
# same as the existing Top 20/Top 10 questions, or pick a month to see
# that month's ranking only. ปีงบประมาณ is also optional, added later
# (see wire_monthly_report_filters()) to narrow further by fiscal year
# without disturbing the เดือน wiring these already had -- it uses
# fact_opd_visit/fact_ipd_admission' own `fiscal_year` column
# directly (equality), same as every other card sourced from those two
# tables. All four ICD-10 rank cards show the top 10,
# matching the hospital report's own "10 อันดับ" framing.
ICD10_RANK_OPD_SQL = (
    "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
    "COALESCE(opd_problem, '(no description available)') AS problem, "
    "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS visit_count "
    "FROM gold.fact_opd_visit LEFT JOIN gold.dim_diagnosis USING (icd10) "
    "WHERE icd10 IS NOT NULL [[AND {{opd_month}}]] [[AND fiscal_year = {{fiscal_year}}]] "
    "GROUP BY icd10, opd_problem ORDER BY visit_count DESC LIMIT 10"
)

ICD10_RANK_IPD_SQL = (
    "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
    "COALESCE(ipd_problem, '(no description available)') AS problem, "
    "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS admission_count "
    "FROM gold.fact_ipd_admission LEFT JOIN gold.dim_diagnosis USING (icd10) "
    "WHERE icd10 IS NOT NULL [[AND {{ipd_month}}]] [[AND fiscal_year = {{fiscal_year}}]] "
    "GROUP BY icd10, ipd_problem ORDER BY admission_count DESC LIMIT 10"
)

ICD10_RANK_OPD_NAME = "10 อันดับโรคผู้ป่วยนอกรายเดือน"  # renamed in the GUI from "ICD-10 Rank - OPD (by Month)"
ICD10_RANK_IPD_NAME = "10 อันดับโรคผู้ป่วยในรายเดือน"  # renamed in the GUI from "ICD-10 Rank - IPD (by Month)"

# Same ranking, but a fixed rolling window instead of a user-picked
# month: the last 3 FULL calendar months, always excluding the current
# (partial) month. The window is computed from CURDATE() every time the
# question runs, so it rolls forward automatically -- no เดือน filter
# widget on these two, but ปีงบประมาณ was added the same way as above.
#   window start (inclusive): first day of 3 months ago
#   window end   (exclusive): first day of the current month
ICD10_RANK_OPD_3MO_SQL = (
    "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
    "COALESCE(opd_problem, '(no description available)') AS problem, "
    "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS visit_count "
    "FROM gold.fact_opd_visit LEFT JOIN gold.dim_diagnosis USING (icd10) "
    "WHERE icd10 IS NOT NULL "
    "AND `date` >= DATE_SUB(DATE_FORMAT(CURDATE(), '%Y-%m-01'), INTERVAL 3 MONTH) "
    "AND `date` < DATE_FORMAT(CURDATE(), '%Y-%m-01') "
    "[[AND fiscal_year = {{fiscal_year}}]] "
    "GROUP BY icd10, opd_problem ORDER BY visit_count DESC LIMIT 10"
)

ICD10_RANK_IPD_3MO_SQL = (
    "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
    "COALESCE(ipd_problem, '(no description available)') AS problem, "
    "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS admission_count "
    "FROM gold.fact_ipd_admission LEFT JOIN gold.dim_diagnosis USING (icd10) "
    "WHERE icd10 IS NOT NULL "
    "AND `date` >= DATE_SUB(DATE_FORMAT(CURDATE(), '%Y-%m-01'), INTERVAL 3 MONTH) "
    "AND `date` < DATE_FORMAT(CURDATE(), '%Y-%m-01') "
    "[[AND fiscal_year = {{fiscal_year}}]] "
    "GROUP BY icd10, ipd_problem ORDER BY admission_count DESC LIMIT 10"
)

ICD10_RANK_OPD_3MO_NAME = "10 อันดับโรคผู้ป่วยนอกย้อนหลัง 3 เดือน"  # renamed from "ICD-10 Rank - OPD (Last 3 Full Months)"
ICD10_RANK_IPD_3MO_NAME = "10 อันดับโรคผู้ป่วยในย้อนหลัง 3 เดือน"  # renamed from "ICD-10 Rank - IPD (Last 3 Full Months)"


def wire_shared_month_filter(
    session: str, dashboard_id: int, mappings: list[tuple[int, str]], filter_name: str = "Month",
) -> None:
    """Adds ONE dashboard-level Month filter and links it to every
    (card_id, template_tag_name) pair in `mappings`, so picking a month
    once updates all of them together -- instead of each card only
    having its own separate filter widget when viewed standalone. A
    card_id can appear more than once (e.g. a card with both an
    `opd_month` and an `ipd_month` tag that both need the same shared
    filter) -- every (card_id, tag_name) pair gets its own mapping
    entry, grouped by card_id, not collapsed to one per card.
    `filter_name` lets two different dashboards each have their own
    independently-named shared filter over the same cards (e.g. "Month"
    on one, the Thai "เดือน" on another) -- the slug is derived the same
    way Metabase's own GUI derives it (percent-encoded UTF-8 for
    non-ASCII names), so it matches exactly what the GUI would produce.
    """
    filter_slug = urllib.parse.quote(filter_name.strip().lower().replace(" ", "_"))
    shared_param_id = str(uuid.uuid4())
    dashboard = api("GET", f"/api/dashboard/{dashboard_id}", session=session)
    tags_by_card: dict[int, list[str]] = {}
    for card_id, tag_name in mappings:
        tags_by_card.setdefault(card_id, []).append(tag_name)

    new_dashcards = []
    for dc in dashboard["dashcards"]:
        entry = {
            "id": dc["id"], "card_id": dc["card_id"], "row": dc["row"], "col": dc["col"],
            "size_x": dc["size_x"], "size_y": dc["size_y"],
        }
        if dc["card_id"] in tags_by_card:
            entry["parameter_mappings"] = [
                {
                    "parameter_id": shared_param_id,
                    "card_id": dc["card_id"],
                    "target": ["dimension", ["template-tag", tag_name], {"stage-number": 0}],
                }
                for tag_name in tags_by_card[dc["card_id"]]
            ]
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
    log(f"wired shared Month filter on dashboard {dashboard_id} to {len(tags_by_card)} card(s)")


# ---------------------------------------------------------------------------
# Dashboard OPD -- two shared dashboard-level filters, ปีงบประมาณ (Thai
# fiscal year) and กรองระหว่างวัน (date range, defaults to today), reused
# across nearly every card in it. ปีงบประมาณ can't be a Field Filter --
# a Buddhist fiscal year doesn't map onto a single column value, so each
# card computes its own Gregorian boundary inline from the picked year
# via _fy_clause() below (except fact_opd_visit/fact_ipd_admission
# cards elsewhere in this file, which already have a real `fiscal_year`
# column and don't need this). กรองระหว่างวัน IS a real Field Filter
# (date/all-options) bound to each card's own date column.
#
# Every one of these cards needs a live field-id lookup, so (like the
# ICD10_RANK_* questions above) they're built here, not in the static
# QUESTIONS list.
# ---------------------------------------------------------------------------
OPD_FISCAL_YEARS = ["2568", "2569", "2570", "2571"]


def _fy_tag(tag_name: str = "fiscal_year", default: str | None = None) -> dict:
    return {"id": str(uuid.uuid4()), "name": tag_name, "display-name": tag_name, "type": "text", "default": default}


def _dr_tag(tag_name: str, field_id: int) -> dict:
    return {
        "id": str(uuid.uuid4()), "name": tag_name, "display-name": tag_name, "type": "dimension",
        "dimension": ["field", field_id, None], "widget-type": "date/all-options", "default": None,
    }


def _fy_clause(col: str, tag: str = "fiscal_year") -> str:
    """Optional [[AND ...]] block computing a Thai fiscal year's
    Gregorian boundary from a plain text parameter -- same Buddhist-year
    convention as gold.fact_opd_visit.fiscal_year's own comment
    (Oct-Dec rolls into the NEXT Buddhist year)."""
    return (
        "[[AND " + col + " >= STR_TO_DATE(CONCAT(CAST({{" + tag + "}} AS SIGNED) - 544, '-10-01'), '%Y-%m-%d')"
        " AND " + col + " < STR_TO_DATE(CONCAT(CAST({{" + tag + "}} AS SIGNED) - 543, '-10-01'), '%Y-%m-%d')]]"
    )


def build_opd_filterable_questions(session: str, db_id: int, card_ids_by_name: dict[str, int]) -> None:
    """Creates/overwrites every OPD-only card on "Dashboard OPD" that
    responds to the ปีงบประมาณ/กรองระหว่างวัน filters: edits of 13
    pre-existing cards (moved out of QUESTIONS because they need a live
    field-id lookup) plus 13 brand-new ones. Mutates `card_ids_by_name`
    in place, same contract as the QUESTIONS loop in main().
    """
    op_date = get_field_id(session, db_id, "fact_opd_visit", "date")
    ap_date = get_field_id(session, db_id, "fact_appointment", "date")
    wt_date = get_field_id(session, db_id, "fact_opd_waiting_time", "visit_date")
    ro_date = get_field_id(session, db_id, "fact_referral", "visit_date")
    r48_date = get_field_id(session, db_id, "fact_revisit_48hr", "last_visit_date")
    r72_date = get_field_id(session, db_id, "fact_revisit_72hr", "revisit_date")
    pow_date = get_field_id(session, db_id, "fact_ipd_admission", "date")

    def make(name, display, sql, tags, description):
        card_ids_by_name[name] = create_question(session, db_id, name, display, sql, description, template_tags=tags)

    # --- edited cards (both filters, unless noted) ---
    make("ผู้ป่วยนอกรวม (เคส)", "scalar",
         "SELECT COUNT(*) AS opd_visits\nFROM gold.fact_opd_visit\nWHERE 1=1\n"
         "[[AND fiscal_year = {{fiscal_year}}]]\n[[AND {{date_range}}]]",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", op_date)},
         "Total OPD visits in the selected fiscal year / date range (defaults to today).")

    make("ผู้ป่วยนัดหมายทั้งหมด", "scalar",
         "SELECT COUNT(*) AS appointments\nFROM gold.fact_appointment\nWHERE 1=1\n"
         + _fy_clause("`date`") + "\n[[AND {{date_range}}]]",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", ap_date)},
         "Total scheduled OPD appointments in the selected fiscal year / date range (defaults to today).")

    make("อัตราการขาดนัด %", "scalar",
         # COALESCE(...,0): an empty-today (or any empty-filter) period
         # has COUNT(*)=0, so the raw division is NULL -- Metabase's
         # scalar display renders that as the literal text "null"
         # instead of blank/zero, confusing-looking and caught by
         # actually opening the dashboard with the default "today"
         # filter, not just checking the query result shape.
         "SELECT COALESCE(ROUND(100.0 * SUM(CASE WHEN status = 'no-show' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 1), 0) AS noshow_rate_pct\n"
         "FROM gold.fact_appointment\nWHERE 1=1\n" + _fy_clause("`date`") + "\n[[AND {{date_range}}]]",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", ap_date)},
         "Share of scheduled appointments where the patient did not show up, in the selected period.")

    make("เวลารอคอย ME (นาที)", "scalar",
         _median_scalar_sql(
             "total_wait_min", "gold.fact_opd_waiting_time",
             _fy_clause("visit_date") + "\n    [[AND {{date_range}}]]",
         ),
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", wt_date)},
         "Median (not average) total elapsed time from registration to medicine dispense, in the selected "
         "period.")

    make("สัดส่วนผู้ป่วยนอกตามสิทธิการรักษา", "pie",
         "SELECT payor, COUNT(*) AS visit_count\nFROM gold.fact_opd_visit\nWHERE payor IS NOT NULL\n"
         "[[AND fiscal_year = {{fiscal_year}}]]\n[[AND {{date_range}}]]\nGROUP BY payor ORDER BY visit_count DESC",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", op_date)},
         "OPD visit share by payor scheme, in the selected fiscal year / date range.")

    stage_cols = {
        "รอคัดกรอง ME (นาที)": ("screening_wait_min", "Median (not average) wait from registration to arrival/triage, in the selected period."),
        "รอซักประวัติ ME (นาที)": ("history_taking_wait_min", "Median (not average) wait from arrival to being sent to the doctor's queue, in the selected period."),
        "รอพบแพทย์ ME (นาที)": ("doctor_wait_min", "Median (not average) wait from being queued to consultation start, in the selected period."),
        "ระยะเวลาตรวจรักษา ME (นาที)": ("consultation_min", "Median (not average) consultation duration, in the selected period."),
        "รอชำระเงิน ME (นาที)": ("billing_wait_min", "Median (not average) wait between medical and financial discharge, in the selected period."),
        "รอยา ME (นาที)": ("pharmacy_wait_min", "Median (not average) wait at the pharmacy after financial discharge, in the selected period."),
    }
    for name, (col, description) in stage_cols.items():
        make(name, "scalar",
             _median_scalar_sql(
                 col, "gold.fact_opd_waiting_time",
                 _fy_clause("visit_date") + "\n    [[AND {{date_range}}]]",
             ),
             {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", wt_date)}, description)

    # 12-Month Waiting Time Summary -- went ปีงบประมาณ-only -> both
    # filters -> back to ปีงบประมาณ-only, the date_range tag dropped
    # entirely each time this flipped (not just left unwired). Same
    # reasoning as every other monthly trend card on this dashboard:
    # a single-day date_range value degenerates a month-over-month view.
    make("สรุปเวลารอย้อนหลัง 12 เดือน (นาที)", "table",
         _median_grouped_sql(
             "DATE_FORMAT(visit_date, '%Y-%m')", "month",
             [
                 ("screening_wait_min", "screening"), ("history_taking_wait_min", "history_taking"),
                 ("doctor_wait_min", "wait_for_doctor"), ("consultation_min", "consultation"),
                 ("billing_wait_min", "billing"), ("pharmacy_wait_min", "pharmacy"),
                 ("total_wait_min", "total"),
             ],
             _fy_clause("visit_date"), order_by="`month` DESC", limit="12",
         ),
         {"fiscal_year": _fy_tag()},
         "Monthly median (not average) of every wait stage, most recent month first, in the selected fiscal "
         "year only -- not filterable by กรองระหว่างวัน, by explicit request.")

    # Originally a GUI-built, hardcoded "today only" card keyed on
    # `regis` (registration time). "OPD Visits by Hour of Day" (keyed on
    # `arrived` instead) was renamed to "ผู้ป่วยนอกแยกตามช่วงเวลา" and
    # filter-wired first, then deleted outright in favor of this one --
    # the person judged the two near-duplicate hourly charts (arrived
    # vs. regis) weren't worth keeping both, and preferred the live
    # registration-time view. Renamed (dropped "วันนี้" since it's no
    # longer always today) when this one was filter-wired.
    make("สถิติจำนวนผู้เข้ารับบริการ OPD รายชั่วโมง (ลงทะเบียน)", "line",
         "SELECT h.hour_label AS hour_of_day, COUNT(fact_opd_waiting_time.`regis`) AS total_registrations\n"
         "FROM gold.dim_hour h\nLEFT JOIN gold.fact_opd_waiting_time\n"
         "    ON HOUR(fact_opd_waiting_time.`regis`) = h.hour_of_day\n"
         "    " + _fy_clause("fact_opd_waiting_time.visit_date") + "\n"
         "    [[AND {{date_range}}]]\nGROUP BY h.hour_of_day, h.hour_label\nORDER BY h.hour_of_day",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", wt_date)},
         "OPD registrations by hour, keyed on regis (registration time). Responds to the shared "
         "ปีงบประมาณ/กรองระหว่างวัน filters when placed on a dashboard, and has its own filter widgets "
         "when viewed standalone (defaults to today, same as every other OPD card).")

    # --- brand-new cards ---
    make("การส่งต่อผู้ป่วยรวม (ครั้ง)", "scalar",
         "SELECT COUNT(*) AS referrals_out\nFROM gold.fact_referral\nWHERE 1=1\n"
         + _fy_clause("visit_date") + "\n[[AND {{date_range}}]]",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", ro_date)},
         "Total OPD visits referred out to another facility, in the selected period.")

    make("ผู้ป่วยที่ได้รับบริการ (ไม่ซ้ำ)", "scalar",
         "SELECT COUNT(DISTINCT hn) AS distinct_patients\nFROM gold.fact_opd_visit\nWHERE 1=1\n"
         "[[AND fiscal_year = {{fiscal_year}}]]\n[[AND {{date_range}}]]",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", op_date)},
         "Distinct OPD patients (by hashed HN) served in the selected fiscal year / date range.")

    make("สัดส่วนสถานะการนัดหมาย", "pie",
         "SELECT status, COUNT(*) AS appointment_count\nFROM gold.fact_appointment\nWHERE status IS NOT NULL\n"
         + _fy_clause("`date`") + "\n[[AND {{date_range}}]]\nGROUP BY status ORDER BY appointment_count DESC",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", ap_date)},
         "Share of appointments by outcome status, in the selected period.")

    # Started with both filters, later restricted to ปีงบประมาณ only by
    # explicit request -- the date_range tag was dropped entirely, not
    # just left unwired (same treatment as the two monthly trend cards
    # on "คุณภาพการรักษา").
    make("อัตราการขาดนัดรายเดือน", "line",
         "SELECT DATE_FORMAT(`date`, '%Y-%m') AS `month`, "
         "ROUND(100.0 * SUM(CASE WHEN status = 'no-show' THEN 1 ELSE 0 END) / COUNT(*), 1) AS noshow_rate_pct\n"
         "FROM gold.fact_appointment\nWHERE 1=1\n" + _fy_clause("`date`") + "\n"
         "GROUP BY `month` ORDER BY `month`",
         {"fiscal_year": _fy_tag()},
         "Monthly no-show rate trend, in the selected fiscal year only -- not filterable by กรองระหว่างวัน, "
         "by explicit request.")

    make("สถานที่ที่ถูกส่งต่อบ่อยที่สุด", "bar",
         "SELECT refer_to, COUNT(*) AS referral_count\nFROM gold.fact_referral\nWHERE refer_to IS NOT NULL\n"
         + _fy_clause("visit_date") + "\n[[AND {{date_range}}]]\nGROUP BY refer_to ORDER BY referral_count DESC",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", ro_date)},
         "Most common referral-out destinations, in the selected period.")

    # Same ปีงบประมาณ-only treatment as อัตราการขาดนัดรายเดือน above.
    make("แนวโน้มผู้ป่วยนอกรายเดือน", "line",
         "SELECT DATE_FORMAT(`date`, '%Y-%m') AS `month`, CAST(SUM(visit_count) AS SIGNED) AS visit_count\n"
         "FROM gold.agg_opd_visit_daily\nWHERE 1=1\n[[AND fiscal_year = {{fiscal_year}}]]\n"
         "GROUP BY `month` ORDER BY `month`",
         {"fiscal_year": _fy_tag()},
         "Monthly OPD visit volume trend, in the selected fiscal year only -- not filterable by "
         "กรองระหว่างวัน, by explicit request.")

    make("จำนวนผู้ป่วยกลับมารักษาซ้ำภายใน 48 ชม.", "scalar",
         "SELECT COUNT(*) AS revisit_48hr_count\nFROM gold.fact_revisit_48hr\nWHERE 1=1\n"
         + _fy_clause("last_visit_date") + "\n[[AND {{date_range}}]]",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", r48_date)},
         "Count of unplanned OPD revisits within 48 hours. Filtered by the PRIOR visit's date -- this "
         "report shape has no column for the revisit's own date.")

    make("จำนวนผู้ป่วยกลับมารักษาซ้ำภายใน 72 ชม.", "scalar",
         "SELECT COUNT(*) AS revisit_72hr_count\nFROM gold.fact_revisit_72hr\nWHERE 1=1\n"
         + _fy_clause("revisit_date") + "\n[[AND {{date_range}}]]",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", r72_date)},
         "Count of unplanned OPD revisits within 72 hours, filtered by the revisit's own date.")

    # Started with both filters on each UNION branch (fiscal_year_48 +
    # fiscal_year_72 + date_range_48 + date_range_72, four tags total),
    # then restricted to ปีงบประมาณ only (fiscal_year_48/72, two tags).
    # Discovered from the live dashboard that mapping ONE shared
    # parameter to TWO DIFFERENT template tags on the SAME card is
    # unreliable in Metabase -- only one of the two tags actually
    # receives the value when the dashboard resolves its own stored
    # parameter_mappings (confirmed by querying through the real
    # dashcard-query endpoint, not just /api/card/:id/query with an
    # explicitly-constructed parameters list, which masks the bug since
    # it bypasses that resolution step). Fixed by merging the two
    # fiscal-year tags into ONE "fiscal_year" tag referenced in both
    # UNION branches -- same value, substituted twice, one mapping.
    make("แนวโน้มผู้ป่วยกลับมารักษาซ้ำรายเดือน", "bar",
         "SELECT DATE_FORMAT(last_visit_date, '%Y-%m') AS `month`, '48hr' AS revisit_kind, COUNT(*) AS revisit_count\n"
         "FROM gold.fact_revisit_48hr\nWHERE last_visit_date IS NOT NULL\n"
         + _fy_clause("last_visit_date") + "\nGROUP BY `month`\n"
         "UNION ALL\n"
         "SELECT DATE_FORMAT(revisit_date, '%Y-%m') AS `month`, '72hr' AS revisit_kind, COUNT(*) AS revisit_count\n"
         "FROM gold.fact_revisit_72hr\nWHERE revisit_date IS NOT NULL\n"
         + _fy_clause("revisit_date") + "\nGROUP BY `month`\n"
         "ORDER BY `month`",
         {"fiscal_year": _fy_tag()},
         "Unplanned OPD revisits within 48 or 72 hours, by month, in the selected fiscal year only -- not "
         "filterable by กรองระหว่างวัน, by explicit request. The 48hr branch is filtered by the prior "
         "visit's date (no revisit-own-date column exists for that report shape); the 72hr branch is "
         "filtered by the revisit's own date.")

    make("สัดส่วนประเภทการส่งต่อ", "pie",
         "SELECT refer_category, COUNT(*) AS referral_count\nFROM gold.fact_referral\n"
         "WHERE refer_category IS NOT NULL\n" + _fy_clause("visit_date") + "\n[[AND {{date_range}}]]\n"
         "GROUP BY refer_category",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", ro_date)},
         "Share of referrals-out by urgency category, in the selected period.")

    make("สาเหตุการส่งต่อผู้ป่วย", "pie",
         "SELECT cause, COUNT(*) AS referral_count\nFROM gold.fact_referral\nWHERE cause IS NOT NULL\n"
         + _fy_clause("visit_date") + "\n[[AND {{date_range}}]]\nGROUP BY cause ORDER BY referral_count DESC",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", ro_date)},
         "Share of referrals-out by stated cause (specialist need, equipment, bed capacity, patient "
         "preference, etc.), in the selected period.")

    # Started with both filters, later restricted to ปีงบประมาณ only by
    # explicit request (same as แนวโน้มผู้ป่วยกลับมารักษาซ้ำรายเดือน) --
    # the date_range tag was dropped entirely, not just left unwired.
    make("แนวโน้มอัตราการส่งต่อฉุกเฉินรายเดือน", "line",
         "SELECT DATE_FORMAT(visit_date, '%Y-%m') AS `month`, "
         "ROUND(100.0 * SUM(CASE WHEN refer_category = 'emergency' THEN 1 ELSE 0 END) / COUNT(*), 1) AS emergency_rate_pct\n"
         "FROM gold.fact_referral\nWHERE 1=1\n" + _fy_clause("visit_date") + "\n"
         "GROUP BY `month` ORDER BY `month`",
         {"fiscal_year": _fy_tag()},
         "Monthly trend of the share of referrals-out categorized as emergency, in the selected fiscal year "
         "only -- not filterable by กรองระหว่างวัน, by explicit request.")

    # Created with no placement request ("just create the cards, no
    # placement"). The OPD one was later placed on Dashboard OPD's
    # "ภาพรวม" (see DASHBOARDS above) and wired to both shared filters;
    # the IPD one is still unplaced -- putting it here would break this
    # dashboard's OPD-only scope. Both still use fact_opd_visit/
    # fact_ipd_admission' own `fiscal_year` column directly (equality,
    # like the other cards sourced from those two tables), same reason
    # as everywhere else those tables are used in this file.
    make("10 อันดับโรคผู้ป่วยนอก", "table",
         "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
         "COALESCE(opd_problem, '(no description available)') AS problem, "
         "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS visit_count\n"
         "FROM gold.fact_opd_visit LEFT JOIN gold.dim_diagnosis USING (icd10)\nWHERE icd10 IS NOT NULL\n"
         "[[AND fiscal_year = {{fiscal_year}}]]\n[[AND {{date_range}}]]\n"
         "GROUP BY icd10, opd_problem ORDER BY visit_count DESC LIMIT 10",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", op_date)},
         "Top 10 OPD diagnoses by visit count, in the selected fiscal year / date range (defaults to today).")

    make("10 อันดับโรคผู้ป่วยใน", "table",
         "SELECT ROW_NUMBER() OVER (ORDER BY COUNT(*) DESC) AS `rank`, icd10, "
         "COALESCE(ipd_problem, '(no description available)') AS problem, "
         "COUNT(DISTINCT hn) AS distinct_patients, COUNT(*) AS admission_count\n"
         "FROM gold.fact_ipd_admission LEFT JOIN gold.dim_diagnosis USING (icd10)\nWHERE icd10 IS NOT NULL\n"
         "[[AND fiscal_year = {{fiscal_year}}]]\n[[AND {{date_range}}]]\n"
         "GROUP BY icd10, ipd_problem ORDER BY admission_count DESC LIMIT 10",
         {"fiscal_year": _fy_tag(), "date_range": _dr_tag("date_range", pow_date)},
         "Top 10 IPD diagnoses by admission count, in the selected fiscal year / date range (defaults to today).")


# ---------------------------------------------------------------------------
# รายงานรายเดือน -- built to replace a real reference hospital's monthly PDF
# report (screenshots/pages a person shared in conversation), as far as this
# project's gold data actually supports. Each buildable section gets a
# single-month card (filterable by this dashboard's existing "เดือน" picker)
# and a fixed-window "last 3 calendar months including the current one"
# trend card (CURDATE()-relative, matching the PDF's own "สถิติย้อนหลัง 3
# เดือน" framing -- not filterable by เดือน, same reasoning as every other
# fixed-window card elsewhere in this file).
#
# Deliberately NOT built here, because no gold table/column covers them:
#   - visit counts by service type (specialty clinic / digital-medicine /
#     psychology counseling) -- this project's gold only distinguishes
#     OPD vs IPD, no finer service-type dimension exists anywhere.
#   - insurance billed/paid amounts by company, and OP-referral
#     fund-deduction costs by responsible unit -- no financial/claims
#     table exists in gold at all (the same "Fund Transfer / claim data"
#     gap flagged as out-of-scope since this project's README was written).
#   - student wound-dressing-specific visit counts -- approximated instead
#     with ALL student-payor OPD visits (see the card's own description),
#     since no wound-dressing ICD-10/procedure code exists in this
#     project's mock diagnosis catalog (confirmed against the real PDF's
#     own top-10, which shows "Attention to surgical dressings and
#     sutures" at #3 -- a genuine catalog gap, not an oversight).
# ---------------------------------------------------------------------------
def build_monthly_report_questions(session: str, db_id: int, card_ids_by_name: dict[str, int]) -> None:
    op_date = get_field_id(session, db_id, "fact_opd_visit", "date")

    def month_tag(name, field_id):
        return {
            "id": str(uuid.uuid4()), "name": name, "display-name": name, "type": "dimension",
            "dimension": ["field", field_id, None], "widget-type": "date/month-year", "default": None,
        }

    def text_month_tag(name):
        # Plain text tag (format "YYYY-MM"), referenced multiple times via manual date
        # arithmetic -- never map one shared dashboard parameter to two different
        # template tags on the same card (see wire_opd_filters() docstring for why).
        return {
            "id": str(uuid.uuid4()), "name": name, "display-name": name, "type": "text", "default": None,
        }

    def make(name, display, sql, tags, description, viz=None):
        if viz:
            VIZ_SETTINGS[name] = viz
        card_ids_by_name[name] = create_question(session, db_id, name, display, sql, description, template_tags=tags)

    make("สรุปการให้บริการแยกตามสิทธิการรักษา (รายเดือน)", "table",
         "SELECT payor,\n"
         "    SUM(CASE WHEN source = 'OPD' THEN 1 ELSE 0 END) AS opd_count,\n"
         "    SUM(CASE WHEN source = 'IPD' THEN 1 ELSE 0 END) AS ipd_count,\n"
         "    COUNT(*) AS total_count\n"
         "FROM (\n"
         "    SELECT payor, 'OPD' AS source FROM gold.fact_opd_visit\n"
         "    WHERE payor IS NOT NULL\n"
         "    [[AND `date` >= STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d')\n"
         "      AND `date` < DATE_ADD(STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d'), INTERVAL 1 MONTH)]]\n"
         "    UNION ALL\n"
         "    SELECT payor, 'IPD' AS source FROM gold.fact_ipd_admission\n"
         "    WHERE payor IS NOT NULL\n"
         "    [[AND `date` >= STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d')\n"
         "      AND `date` < DATE_ADD(STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d'), INTERVAL 1 MONTH)]]\n"
         ") combined\nGROUP BY payor ORDER BY total_count DESC",
         {"month": text_month_tag("month")},
         "OPD+IPD visit/admission counts by payor scheme, for the selected month (เดือน filter). Replicates "
         "the PDF report's single-month payor breakdown. Uses one shared plain-text month tag referenced "
         "in both branches instead of two Field Filter tags, since mapping one dashboard parameter to two "
         "tags on the same card silently filters only one of them on the real dashboard query path.")

    make("สรุปการให้บริการแยกตามสิทธิการรักษา (ย้อนหลัง 3 เดือน)", "pivot",
         "SELECT payor, DATE_FORMAT(`date`, '%Y-%m') AS month, COUNT(*) AS total_count\n"
         "FROM (\n"
         "    SELECT `date`, payor FROM gold.fact_opd_visit\n"
         "    WHERE payor IS NOT NULL AND `date` >= DATE_SUB(CURDATE(), INTERVAL 2 MONTH)\n"
         "    UNION ALL\n"
         "    SELECT `date`, payor FROM gold.fact_ipd_admission\n"
         "    WHERE payor IS NOT NULL AND `date` >= DATE_SUB(CURDATE(), INTERVAL 2 MONTH)\n"
         ") combined\nGROUP BY payor, month\nORDER BY payor, month",
         {},
         "OPD+IPD visit/admission total counts by payor scheme, for the trailing 3 calendar months including "
         "the current (partial) month -- CURDATE()-relative, a fixed rolling window like the PDF's own "
         "'สถิติย้อนหลัง 3 เดือน' section, not filterable by เดือน. Pivoted: payor as rows, month as columns, "
         "total_count as the value.",
         viz={"pivot_table.column_split": {"rows": ["payor"], "columns": ["month"], "values": ["total_count"]}})

    make("จำนวนนักศึกษาที่เข้ารับบริการ (รายเดือน)", "table",
         "SELECT COUNT(DISTINCT hn) AS student_count, COUNT(*) AS visit_count\n"
         "FROM gold.fact_opd_visit\nWHERE payor LIKE 'นักศึกษา%'\n[[AND {{month}}]]",
         {"month": month_tag("month", op_date)},
         "Distinct student patients and visit count (payor = นักศึกษา*), for the selected month. Approximates "
         "the PDF's 'จำนวนนักศึกษาที่เข้ารับการล้างแผล' -- counts ALL student OPD visits, not wound-dressing "
         "visits specifically, since no such ICD-10/procedure code exists in this project's mock diagnosis "
         "catalog (a real, confirmed data gap, not an oversight).")

    make("จำนวนนักศึกษาที่เข้ารับบริการ (ย้อนหลัง 3 เดือน)", "line",
         "SELECT DATE_FORMAT(`date`, '%Y-%m') AS month, COUNT(DISTINCT hn) AS student_count, COUNT(*) AS visit_count\n"
         "FROM gold.fact_opd_visit\n"
         "WHERE payor LIKE 'นักศึกษา%' AND `date` >= DATE_SUB(CURDATE(), INTERVAL 2 MONTH)\nGROUP BY month ORDER BY month",
         {},
         "Same as above, trailing 3 calendar months including the current (partial) month -- CURDATE()-"
         "relative, not filterable by เดือน.",
         viz={"graph.dimensions": ["month"], "graph.metrics": ["visit_count", "student_count"]})

    make("อัตราการส่งต่อผู้ป่วย (รายเดือน)", "table",
         "SELECT\n"
         "    (SELECT COUNT(*) FROM gold.fact_referral WHERE 1=1\n"
         "     [[AND visit_date >= STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d')\n"
         "       AND visit_date < DATE_ADD(STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d'), INTERVAL 1 MONTH)]]\n"
         "    ) AS refer_count,\n"
         "    (SELECT COUNT(*) FROM gold.fact_opd_visit WHERE 1=1\n"
         "     [[AND `date` >= STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d')\n"
         "       AND `date` < DATE_ADD(STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d'), INTERVAL 1 MONTH)]]\n"
         "    ) AS opd_count,\n"
         "    ROUND(100.0 * (SELECT COUNT(*) FROM gold.fact_referral WHERE 1=1\n"
         "     [[AND visit_date >= STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d')\n"
         "       AND visit_date < DATE_ADD(STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d'), INTERVAL 1 MONTH)]]\n"
         "    )\n"
         "        / NULLIF((SELECT COUNT(*) FROM gold.fact_opd_visit WHERE 1=1\n"
         "     [[AND `date` >= STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d')\n"
         "       AND `date` < DATE_ADD(STR_TO_DATE(CONCAT({{month}}, '-01'), '%Y-%m-%d'), INTERVAL 1 MONTH)]]\n"
         "    ), 0), 1\n"
         "    ) AS refer_rate_pct",
         {"month": text_month_tag("month")},
         "OPD referral-out rate (referrals / total OPD visits), for the selected month. Replicates the PDF's "
         "referral percentage split -- the fund-deduction cost table on the same PDF page isn't buildable, "
         "no financial/fund columns exist in gold.fact_referral. Uses one shared plain-text month tag "
         "instead of two Field Filter tags, for the same reason as the payor-summary card above.")

    make("อัตราการส่งต่อผู้ป่วย (ย้อนหลัง 3 เดือน)", "line",
         "SELECT r.month,\n"
         "    ROUND(100.0 * r.refer_count / NULLIF(o.opd_count, 0), 1) AS refer_rate_pct\n"
         "FROM (\n"
         "    SELECT DATE_FORMAT(visit_date, '%Y-%m') AS month, COUNT(*) AS refer_count\n"
         "    FROM gold.fact_referral WHERE visit_date >= DATE_SUB(CURDATE(), INTERVAL 2 MONTH) GROUP BY month\n"
         ") r\nJOIN (\n"
         "    SELECT DATE_FORMAT(`date`, '%Y-%m') AS month, COUNT(*) AS opd_count\n"
         "    FROM gold.fact_opd_visit WHERE `date` >= DATE_SUB(CURDATE(), INTERVAL 2 MONTH) GROUP BY month\n"
         ") o ON o.month = r.month\nORDER BY r.month",
         {},
         "Same as above, trailing 3 calendar months including the current (partial) month -- CURDATE()-"
         "relative, not filterable by เดือน.",
         viz={"graph.dimensions": ["month"], "graph.metrics": ["refer_rate_pct"]})


# Epi-week (สัปดาห์ระบาดวิทยา) convention used by every card below: Sunday-
# start, via MySQL's YEARWEEK(date, 0) -- mode 0 already defines a week as
# starting Sunday, so it lines up with Thai epidemiological-week practice
# with no extra conversion needed. "This/last epi-week" is always computed
# from MAX(visit_date) in gold.fact_disease_event, via
# DATE_SUB(d, INTERVAL (WEEKDAY(d) + 1) % 7 DAY) to get that date's epi-
# week Sunday (WEEKDAY() is Monday=0..Sunday=6, so (WEEKDAY+1) % 7 is the
# number of days back to the most recent Sunday) -- not CURDATE(), so this
# still works against historical/demo data that doesn't reach today.
_EPI_WEEK_START_EXPR = "DATE_SUB(MAX(visit_date), INTERVAL (WEEKDAY(MAX(visit_date)) + 1) % 7 DAY)"


def build_disease_surveillance_questions(session: str, db_id: int, card_ids_by_name: dict[str, int]) -> None:
    """Creates every card for the new "เฝ้าระวังโรคติดต่อ" dashboard: one
    506-code ranking table (latest vs previous epi-week, with rank
    change), one fiscal-year + 506-code-filterable weekly trend chart,
    and 13 "trend"-display cards (this epi-week vs last) for the 13
    dangerous communicable diseases. See pipeline/sql/gold/03_* and 04_*
    for the underlying reference tables this all joins against, and
    43_fact_disease_event.sql for the OPD+IPD union they join
    to (row-level, so every GROUP BY/epi-week calc happens here, same
    as every other gold-backed card in this file).
    """
    label_field_id = get_field_id(session, db_id, "dim_disease_506", "label")

    card_ids_by_name["อันดับโรคเฝ้าระวัง 506 (สัปดาห์นี้เทียบสัปดาห์ก่อน)"] = create_question(
        session, db_id, "อันดับโรคเฝ้าระวัง 506 (สัปดาห์นี้เทียบสัปดาห์ก่อน)", "table",
        "WITH bounds AS (\n"
        f"    SELECT {_EPI_WEEK_START_EXPR} AS cur_start\n"
        "    FROM gold.fact_disease_event\n"
        "),\n"
        "cur_counts AS (\n"
        "    SELECT m.code_506, COUNT(*) AS case_count\n"
        "    FROM gold.fact_disease_event e\n"
        "    JOIN gold.bridge_disease_506_icd10 m ON m.icd10 = e.icd10\n"
        "    CROSS JOIN bounds b\n"
        "    WHERE e.visit_date BETWEEN b.cur_start AND DATE_ADD(b.cur_start, INTERVAL 6 DAY)\n"
        "    GROUP BY m.code_506\n"
        "),\n"
        "prev_counts AS (\n"
        "    SELECT m.code_506, COUNT(*) AS case_count\n"
        "    FROM gold.fact_disease_event e\n"
        "    JOIN gold.bridge_disease_506_icd10 m ON m.icd10 = e.icd10\n"
        "    CROSS JOIN bounds b\n"
        "    WHERE e.visit_date BETWEEN DATE_SUB(b.cur_start, INTERVAL 7 DAY) AND DATE_SUB(b.cur_start, INTERVAL 1 DAY)\n"
        "    GROUP BY m.code_506\n"
        "),\n"
        "all_ranked AS (\n"
        "    SELECT cat.code_506, cat.label,\n"
        "        COALESCE(cc.case_count, 0) AS cur_cases,\n"
        "        RANK() OVER (ORDER BY COALESCE(cc.case_count, 0) DESC) AS cur_rank,\n"
        "        RANK() OVER (ORDER BY COALESCE(pc.case_count, 0) DESC) AS prev_rank\n"
        "    FROM gold.dim_disease_506 cat\n"
        "    LEFT JOIN cur_counts cc ON cc.code_506 = cat.code_506\n"
        "    LEFT JOIN prev_counts pc ON pc.code_506 = cat.code_506\n"
        ")\n"
        "SELECT code_506 AS `รหัส 506`, label AS `ชื่อโรค`,\n"
        "    cur_cases AS `จำนวนสัปดาห์นี้`, cur_rank AS `อันดับ`,\n"
        "    CASE WHEN cur_rank < prev_rank THEN CONCAT('▲ +', prev_rank - cur_rank)\n"
        "         WHEN cur_rank > prev_rank THEN CONCAT('▼ -', cur_rank - prev_rank)\n"
        "         ELSE '—' END AS `การเปลี่ยนแปลงอันดับ`\n"
        "FROM all_ranked\n"
        "ORDER BY cur_rank",
        "Ranks every 506 code by case count in the latest complete epi-week (Sun-Sat) found in the data, "
        "against the epi-week before it. Rank change (▲/▼/—) compares the two. Every known 506 code is "
        "shown even at 0 cases -- this is always 'latest available', not fiscal-year-filtered.",
    )

    disease_label_tag = {
        "disease_label": {
            "id": str(uuid.uuid4()), "name": "disease_label", "display-name": "รหัส 506",
            "type": "dimension", "dimension": ["field", label_field_id, None],
            "widget-type": "string/=", "default": None,
        }
    }
    # Without this, create_question() falls back to VIZ_SETTINGS.get(name,
    # {}) i.e. no explicit graph.dimensions/graph.metrics -- unlike a card
    # built in the GUI (which infers them from the result), a line chart
    # created via the API with empty visualization_settings renders blank
    # (confirmed live: real, correctly-varying weekly data came back from
    # the query API, but the dashboard chart showed nothing).
    # "graph.x_axis.scale": "ordinal" is required too -- epi_week_label
    # values like "2026-W39" look date-ish enough that Metabase's default
    # "timeseries" x-axis scale tries to parse them as real dates and
    # throws "We encountered an invalid date" on the first ISO-week value
    # that isn't (confirmed live, e.g. "2027-W39" is not a valid date).
    VIZ_SETTINGS["แนวโน้มรายสัปดาห์แยกตามรหัส 506"] = {
        "graph.dimensions": ["epi_week_label"], "graph.metrics": ["case_count"],
        "graph.x_axis.scale": "ordinal",
    }
    card_ids_by_name["แนวโน้มรายสัปดาห์แยกตามรหัส 506"] = create_question(
        session, db_id, "แนวโน้มรายสัปดาห์แยกตามรหัส 506", "line",
        "WITH RECURSIVE fy_days AS (\n"
        "    SELECT STR_TO_DATE(CONCAT(CAST({{fiscal_year}} AS SIGNED) - 544, '-10-01'), '%Y-%m-%d') AS d\n"
        "    UNION ALL\n"
        "    SELECT d + INTERVAL 1 DAY FROM fy_days\n"
        "    WHERE d + INTERVAL 1 DAY < STR_TO_DATE(CONCAT(CAST({{fiscal_year}} AS SIGNED) - 543, '-10-01'), '%Y-%m-%d')\n"
        "),\n"
        "fy_weeks AS (SELECT DISTINCT YEARWEEK(d, 0) AS epi_week FROM fy_days),\n"
        "matching AS (\n"
        "    SELECT e.visit_date\n"
        "    FROM gold.fact_disease_event e\n"
        "    JOIN gold.bridge_disease_506_icd10 m ON m.icd10 = e.icd10\n"
        # Deliberately NOT aliased -- a Field Filter's [[AND {{tag}}]]
        # substitutes the fully-qualified "schema.table.column" it was
        # bound to verbatim, which only resolves if that exact table
        # name (not an alias) appears in the query (confirmed live:
        # aliasing this join as `c` produced "Unknown column
        # 'dim_disease_506.label' in 'where clause'").
        "    JOIN gold.dim_disease_506 ON gold.dim_disease_506.code_506 = m.code_506\n"
        "    WHERE e.fiscal_year = {{fiscal_year}}\n"
        "    [[AND {{disease_label}}]]\n"
        ")\n"
        "SELECT CONCAT(fw.epi_week DIV 100, '-W', LPAD(fw.epi_week MOD 100, 2, '0')) AS epi_week_label,\n"
        "    COUNT(ma.visit_date) AS case_count\n"
        "FROM fy_weeks fw\n"
        "LEFT JOIN matching ma ON YEARWEEK(ma.visit_date, 0) = fw.epi_week\n"
        "GROUP BY fw.epi_week, epi_week_label\n"
        "ORDER BY fw.epi_week",
        "Weekly case count for the selected fiscal year (ปีงบประมาณ), every epi-week included even at 0 "
        "cases. Leave รหัส 506 blank to see every 506-mapped diagnosis combined; pick one code to see just "
        "that disease's trend.",
        template_tags={"fiscal_year": _fy_tag(default="2570"), **disease_label_tag},
    )

    for disease_id, name_en, name_th in DANGEROUS_DISEASES_13:
        card_name = f"แนวโน้ม: {name_th}"
        VIZ_SETTINGS[card_name] = {"graph.dimensions": ["period_start"], "graph.metrics": ["case_count"]}
        card_ids_by_name[card_name] = create_question(
            session, db_id, card_name, "smartscalar",
            "WITH bounds AS (\n"
            f"    SELECT {_EPI_WEEK_START_EXPR} AS cur_start\n"
            "    FROM gold.fact_disease_event\n"
            ")\n"
            "SELECT p.period_start, COUNT(e.icd10) AS case_count\n"
            "FROM (\n"
            "    SELECT DATE_SUB(cur_start, INTERVAL 7 DAY) AS period_start FROM bounds\n"
            "    UNION ALL\n"
            "    SELECT cur_start FROM bounds\n"
            ") p\n"
            "LEFT JOIN gold.fact_disease_event e\n"
            "    ON e.visit_date BETWEEN p.period_start AND DATE_ADD(p.period_start, INTERVAL 6 DAY)\n"
            f"    AND e.icd10 IN (SELECT icd10 FROM gold.bridge_dangerous_disease_icd10 WHERE disease_id = {disease_id})\n"
            "GROUP BY p.period_start\n"
            "ORDER BY p.period_start",
            f"This epi-week's {name_en} case count vs the epi-week before -- a Metabase 'trend' card so it "
            "can drive a future Alert once a case appears. 10 of the 13 diseases have a real ICD-10 code in "
            "the mock generator's diagnosis catalog (so can show nonzero); the 3 with no ICD-10 code assigned "
            "in Thailand's coding system at all (Nipah, Hendra, XDR-TB) always read 0 by definition.",
        )


def build_revenue_questions(session: str, db_id: int, card_ids_by_name: dict[str, int]) -> None:
    """Creates every card for Dashboard OPD's "รายได้" tab (and the one
    KPI reused on "ภาพรวม" -- see DASHBOARDS). gold.fact_revenue_by_payor (OPD)
    is a monthly snapshot (see pipeline/sql/gold/44_*), not a per-row
    log, so every card here is self-contained over report_month -- no
    fiscal_year/date_range wiring needed, same reasoning as the 506
    ranking table and the 13 disease trend cards being left unfiltered.
    the IPD rows of gold.fact_revenue_by_payor exists (same shape) but intentionally has
    no card here -- OPD-only per explicit requirement.
    """
    latest_month_sql = "(SELECT MAX(report_month) FROM gold.agg_revenue_monthly WHERE care_type = 'OPD')"

    card_ids_by_name["รายได้รวมเดือนล่าสุด (OPD)"] = create_question(
        session, db_id, "รายได้รวมเดือนล่าสุด (OPD)", "scalar",
        "SELECT CAST(SUM(total_revenue) AS DECIMAL(14,2)) AS total_revenue\n"
        "FROM gold.agg_revenue_monthly\n"
        f"WHERE care_type = 'OPD' AND report_month = {latest_month_sql}",
        "Total OPD revenue across every payor in the latest month present in gold.fact_revenue_by_payor (OPD).",
    )
    card_ids_by_name["จำนวนผู้ป่วยรวมเดือนล่าสุด (OPD)"] = create_question(
        session, db_id, "จำนวนผู้ป่วยรวมเดือนล่าสุด (OPD)", "scalar",
        "SELECT CAST(SUM(patient_count) AS SIGNED) AS total_patients\n"
        "FROM gold.agg_revenue_monthly\n"
        f"WHERE care_type = 'OPD' AND report_month = {latest_month_sql}",
        "Total OPD patient count across every payor in the latest month present in gold.fact_revenue_by_payor (OPD).",
    )

    VIZ_SETTINGS["แนวโน้มรายได้รายเดือน (12 เดือน)"] = {
        "graph.dimensions": ["report_month"], "graph.metrics": ["total_revenue"],
    }
    card_ids_by_name["แนวโน้มรายได้รายเดือน (12 เดือน)"] = create_question(
        session, db_id, "แนวโน้มรายได้รายเดือน (12 เดือน)", "line",
        "SELECT report_month, total_revenue\n"
        "FROM gold.agg_revenue_monthly\n"
        "WHERE care_type = 'OPD'\n"
        "ORDER BY report_month",
        "Total OPD revenue per month, every month present in gold.fact_revenue_by_payor (OPD).",
    )

    VIZ_SETTINGS["รายได้แยกตามสิทธิการรักษา รายเดือน"] = {
        "graph.dimensions": ["report_month", "payor_name"], "graph.metrics": ["total_revenue"],
        "stackable.stack_type": "stacked",
    }
    card_ids_by_name["รายได้แยกตามสิทธิการรักษา รายเดือน"] = create_question(
        session, db_id, "รายได้แยกตามสิทธิการรักษา รายเดือน", "bar",
        "SELECT report_month, payor_name, SUM(total_revenue) AS total_revenue\n"
        "FROM gold.fact_revenue_by_payor\n"
        "WHERE care_type = 'OPD'\n"
        "GROUP BY report_month, payor_name\n"
        "ORDER BY report_month, payor_name",
        "OPD revenue per month, stacked by payor (สิทธิการรักษา).",
    )

    card_ids_by_name["อันดับสิทธิการรักษาตามรายได้ (เดือนนี้เทียบเดือนก่อน)"] = create_question(
        session, db_id, "อันดับสิทธิการรักษาตามรายได้ (เดือนนี้เทียบเดือนก่อน)", "table",
        "WITH bounds AS (\n"
        f"    SELECT {latest_month_sql} AS cur_month\n"
        "),\n"
        "cur AS (\n"
        "    SELECT r.payor_name, SUM(r.total_revenue) AS revenue\n"
        "    FROM gold.fact_revenue_by_payor r, bounds b\n"
        "    WHERE r.care_type = 'OPD' AND r.report_month = b.cur_month\n"
        "    GROUP BY r.payor_name\n"
        "),\n"
        "prev AS (\n"
        "    SELECT r.payor_name, SUM(r.total_revenue) AS revenue\n"
        "    FROM gold.fact_revenue_by_payor r, bounds b\n"
        "    WHERE r.care_type = 'OPD' AND r.report_month = DATE_SUB(b.cur_month, INTERVAL 1 MONTH)\n"
        "    GROUP BY r.payor_name\n"
        "),\n"
        "ranked AS (\n"
        "    SELECT c.payor_name, c.revenue AS cur_revenue,\n"
        "        RANK() OVER (ORDER BY c.revenue DESC) AS cur_rank,\n"
        "        RANK() OVER (ORDER BY COALESCE(p.revenue, 0) DESC) AS prev_rank\n"
        "    FROM cur c\n"
        "    LEFT JOIN prev p ON p.payor_name = c.payor_name\n"
        ")\n"
        "SELECT payor_name AS `สิทธิการรักษา`, cur_revenue AS `รายได้เดือนนี้`, cur_rank AS `อันดับ`,\n"
        "    CASE WHEN cur_rank < prev_rank THEN CONCAT('▲ +', prev_rank - cur_rank)\n"
        "         WHEN cur_rank > prev_rank THEN CONCAT('▼ -', cur_rank - prev_rank)\n"
        "         ELSE '—' END AS `การเปลี่ยนแปลงอันดับ`\n"
        "FROM ranked\n"
        "ORDER BY cur_rank",
        "Ranks every payor (สิทธิการรักษา) by OPD revenue in the latest month, against the month before. "
        "Rank change (▲/▼/—) compares the two -- same pattern as the 506 ranking table.",
    )


def build_visitor_profile_questions(session: str, db_id: int, card_ids_by_name: dict[str, int]) -> None:
    """Cards for Dashboard OPD's "ลักษณะผู้เข้ารับบริการ" tab. No gender
    card by explicit choice: the OPD export has none, and the appointment
    list only covers about half of OPD patients.

    "New patient" = first visit found anywhere in gold.fact_opd_visit
    (computed before the filters apply), so the data's earliest months
    overstate it. The filtered table is never aliased -- the date Field
    Filter substitutes its fully-qualified column name.
    """
    op_date = get_field_id(session, db_id, "fact_opd_visit", "date")

    def base(both: bool = True) -> str:
        return (
            "base AS (\n"
            "    SELECT hn, age, payor, icd10, opd_problem AS problem, `date` AS visit_date\n"
            "    FROM gold.fact_opd_visit LEFT JOIN gold.dim_diagnosis USING (icd10)\n"
            "    WHERE 1=1\n"
            "    [[AND fiscal_year = {{fiscal_year}}]]\n"
            + ("    [[AND {{date_range}}]]\n" if both else "")
            + ")"
        )

    firsts = "firsts AS (SELECT hn, first_opd_visit_date AS first_date FROM gold.dim_patient)"

    def make(name, display, sql, description, both=True):
        tags = {"fiscal_year": _fy_tag()}
        if both:
            tags["date_range"] = _dr_tag("date_range", op_date)
        card_ids_by_name[name] = create_question(
            session, db_id, name, display, sql, description, template_tags=tags)

    make("สัดส่วนผู้ป่วยใหม่ %", "scalar",
         f"WITH {base()},\n{firsts}\n"
         "SELECT ROUND(100 * COUNT(DISTINCT CASE WHEN b.visit_date = f.first_date THEN b.hn END)\n"
         "    / NULLIF(COUNT(DISTINCT b.hn), 0), 1) AS new_patient_pct\n"
         "FROM base b JOIN firsts f ON f.hn = b.hn",
         "Share of patients in the selection whose first recorded OPD visit falls inside it.")
    make("จำนวนครั้งเฉลี่ยต่อคน", "scalar",
         f"WITH {base()}\n"
         "SELECT ROUND(COUNT(*) / NULLIF(COUNT(DISTINCT hn), 0), 2) AS visits_per_patient FROM base",
         "OPD visits divided by unique patients in the selection.")
    make("สัดส่วนผู้สูงอายุ 60+ %", "scalar",
         f"WITH {base()}\n"
         "SELECT ROUND(100 * COUNT(DISTINCT CASE WHEN age = '60+' THEN hn END)\n"
         "    / NULLIF(COUNT(DISTINCT hn), 0), 1) AS elderly_pct\n"
         "FROM base",
         "Share of unique patients aged 60 or over.")

    VIZ_SETTINGS["จำนวนผู้ป่วยตามกลุ่มอายุ"] = {
        "graph.dimensions": ["age"], "graph.metrics": ["patient_count"], "graph.x_axis.scale": "ordinal",
    }
    make("จำนวนผู้ป่วยตามกลุ่มอายุ", "bar",
         f"WITH {base()}\n"
         "SELECT age, COUNT(DISTINCT hn) AS patient_count FROM base GROUP BY age ORDER BY age",
         "Unique patients per age band.")

    VIZ_SETTINGS["ผู้ป่วยใหม่และผู้ป่วยเก่ารายเดือน"] = {
        "graph.dimensions": ["visit_month", "patient_type"], "graph.metrics": ["patient_count"],
        "graph.x_axis.scale": "ordinal", "stackable.stack_type": "stacked",
    }
    make("ผู้ป่วยใหม่และผู้ป่วยเก่ารายเดือน", "bar",
         f"WITH {base(both=False)},\n{firsts}\n"
         "SELECT DATE_FORMAT(b.visit_date, '%Y-%m') AS visit_month,\n"
         "    CASE WHEN DATE_FORMAT(b.visit_date, '%Y-%m') = DATE_FORMAT(f.first_date, '%Y-%m')\n"
         "         THEN 'ผู้ป่วยใหม่' ELSE 'ผู้ป่วยเก่า' END AS patient_type,\n"
         "    COUNT(DISTINCT b.hn) AS patient_count\n"
         "FROM base b JOIN firsts f ON f.hn = b.hn\n"
         "GROUP BY visit_month, patient_type ORDER BY visit_month, patient_type",
         "Unique patients per month, split by whether that month holds their first recorded visit. "
         "Follows ปีงบประมาณ only, like the other monthly trends.", both=False)

    VIZ_SETTINGS["ความถี่การมารับบริการ"] = {
        "graph.dimensions": ["frequency"], "graph.metrics": ["patient_count"], "graph.x_axis.scale": "ordinal",
    }
    make("ความถี่การมารับบริการ", "bar",
         f"WITH {base()},\n"
         "per_patient AS (SELECT hn, LEAST(COUNT(*), 5) AS visits FROM base GROUP BY hn)\n"
         "SELECT CASE WHEN visits = 5 THEN '5 ครั้งขึ้นไป' ELSE CONCAT(visits, ' ครั้ง') END AS frequency,\n"
         "    COUNT(*) AS patient_count\n"
         "FROM per_patient GROUP BY visits, frequency ORDER BY visits",
         "Patients grouped by how many OPD visits they made in the selection.")

    VIZ_SETTINGS["สิทธิการรักษาแยกตามกลุ่มอายุ"] = {
        "graph.dimensions": ["age", "payor_group"], "graph.metrics": ["visit_count"],
        "graph.x_axis.scale": "ordinal", "stackable.stack_type": "stacked",
    }
    make("สิทธิการรักษาแยกตามกลุ่มอายุ", "bar",
         f"WITH {base()},\n"
         "top_payors AS (SELECT payor FROM base GROUP BY payor ORDER BY COUNT(*) DESC LIMIT 5)\n"
         "SELECT b.age, COALESCE(t.payor, 'อื่นๆ') AS payor_group, COUNT(*) AS visit_count\n"
         "FROM base b LEFT JOIN top_payors t ON t.payor = b.payor\n"
         "GROUP BY b.age, payor_group ORDER BY b.age, payor_group",
         "Visits per age band by payor: the 5 largest payors, the rest as อื่นๆ.")

    make("5 อันดับโรคในแต่ละกลุ่มอายุ", "table",
         f"WITH {base()},\n"
         "ranked AS (\n"
         "    SELECT age, icd10, problem, COUNT(*) AS visit_count,\n"
         "        ROW_NUMBER() OVER (PARTITION BY age ORDER BY COUNT(*) DESC, icd10) AS rn\n"
         "    FROM base GROUP BY age, icd10, problem\n"
         ")\n"
         "SELECT age AS `กลุ่มอายุ`, rn AS `อันดับ`, icd10 AS `ICD-10`, problem AS `โรค`,\n"
         "    visit_count AS `จำนวนครั้ง`\n"
         "FROM ranked WHERE rn <= 5 ORDER BY age, rn",
         "Five most frequent diagnoses within each age band.")


IPD_BEDS = 60


def build_ipd_questions(session: str, db_id: int, card_ids_by_name: dict[str, int]) -> None:
    """Every card on "IPD Dashboard". Period metrics walk gold.dim_date, so a
    day with no admission still counts towards occupancy, and the shared
    ปีงบประมาณ/กรองระหว่างวัน filters bind to the calendar's own columns. A
    patient occupies a bed on a day if admitted on or before it and not yet
    discharged by it (midnight census). Days outside the loaded data are
    ignored.

    No per-ward card: the exports carry only bed codes, with no list mapping
    beds to wards.
    """
    cal_date = get_field_id(session, db_id, "dim_date", "date")
    census_date = get_field_id(session, db_id, "agg_ipd_census_daily", "date")
    stays = (
        "stays AS (\n"
        "    SELECT w.an, w.hn, w.date AS admit_date, x.discharged_date,\n"
        "        w.age, w.payor, w.nationality, w.icd10, g.ipd_problem AS problem\n"
        "    FROM gold.fact_ipd_admission w\n"
        "    LEFT JOIN gold.fact_ipd_discharge x ON x.an = w.an\n"
        "    LEFT JOIN gold.dim_diagnosis g ON g.icd10 = w.icd10\n"
        ")"
    )
    in_data = (
        "`date` >= (SELECT MIN(`date`) FROM gold.fact_ipd_admission)\n"
        "      AND `date` <= (SELECT GREATEST(MAX(admitted_date), MAX(discharged_date))\n"
        "                     FROM gold.fact_ipd_discharge)"
    )

    def days(dated: bool = True) -> str:
        return (
            "days AS (\n"
            "    SELECT `date` AS d FROM gold.dim_date\n"
            f"    WHERE {in_data}\n"
            "    [[AND fiscal_year = {{fiscal_year}}]]\n"
            + ("    [[AND {{date_range}}]]\n" if dated else "")
            + ")"
        )

    def census(dated: bool = True) -> str:
        """FROM/WHERE over the daily census (already limited to days with data)."""
        return (
            "FROM gold.agg_ipd_census_daily\n"
            "WHERE 1=1\n"
            "[[AND fiscal_year = {{fiscal_year}}]]"
            + ("\n[[AND {{date_range}}]]" if dated else "")
        )

    def make(name, display, sql, description, viz=None, filters="both", date_field=None):
        tags = {}
        if filters:
            tags["fiscal_year"] = _fy_tag()
        if filters == "both":
            tags["date_range"] = _dr_tag("date_range", date_field or cal_date)
        if viz:
            VIZ_SETTINGS[name] = viz
        card_ids_by_name[name] = create_question(
            session, db_id, name, display, sql, description, template_tags=tags or None)

    occupied = "s.admit_date <= d.d AND (s.discharged_date IS NULL OR s.discharged_date > d.d)"
    admitted = f"WITH {stays},\n{days()},\nadm AS (SELECT s.* FROM stays s JOIN days d ON s.admit_date = d.d)"
    discharged = (
        f"WITH {days()},\n"
        "dc AS (SELECT x.* FROM gold.fact_ipd_discharge x JOIN days d ON x.discharged_date = d.d)"
    )

    def readmit_rate(table: str) -> str:
        return (
            f"WITH {days()}\n"
            "SELECT ROUND(100 *\n"
            f"    (SELECT COUNT(*) FROM gold.{table} r JOIN days d ON r.last_discharge_date = d.d)\n"
            "    / NULLIF((SELECT COUNT(*) FROM gold.fact_ipd_discharge x\n"
            "              JOIN days d ON x.discharged_date = d.d), 0), 2) AS readmit_pct"
        )

    make("ผู้ป่วยในรวม (IPD)", "scalar",
         f"WITH {stays},\n{days()}\n"
         f"SELECT COUNT(DISTINCT s.an) AS inpatients FROM days d JOIN stays s ON {occupied}",
         "Admissions that occupied a bed at any time in the selected period.")
    make("ผู้ป่วยรับใหม่ (IPD)", "scalar",
         f"SELECT CAST(COALESCE(SUM(admissions), 0) AS SIGNED) AS admissions\n{census()}",
         "Admissions in the selected period.", date_field=census_date)
    make("ผู้ป่วยจำหน่าย (IPD)", "scalar",
         f"SELECT CAST(COALESCE(SUM(discharges), 0) AS SIGNED) AS discharges\n{census()}",
         "Discharges in the selected period.", date_field=census_date)
    make("อัตราครองเตียง % (IPD)", "scalar",
         f"SELECT ROUND(100 * SUM(occupied_beds) / NULLIF({IPD_BEDS} * COUNT(*), 0), 1) AS occupancy_pct\n"
         f"{census()}",
         f"Patient-days divided by {IPD_BEDS} beds times the days in the selected period.",
         date_field=census_date)
    make("วันนอนเฉลี่ย (IPD)", "scalar",
         f"{discharged}\nSELECT ROUND(AVG(los), 2) AS average_los FROM dc",
         "Average length of stay of patients discharged in the selected period.")
    make("อัตรากลับมานอนซ้ำใน 24 ชม. % (IPD)", "scalar", readmit_rate("fact_readmit_24hr"),
         "24-hour readmissions per 100 discharges, dated by the previous discharge.")
    make("อัตรากลับมานอนซ้ำใน 28 วัน % (IPD)", "scalar", readmit_rate("fact_readmit_28day"),
         "28-day readmissions per 100 discharges, dated by the previous discharge.")

    make("แนวโน้มผู้ป่วยรับใหม่และจำหน่าย (12 เดือน)", "combo",
         "WITH months AS (\n"
         "    SELECT DATE_FORMAT(`date`, '%Y-%m') AS m, MAX(`date`) AS last_day,\n"
         "        CAST(SUM(admissions) AS SIGNED) AS admitted, CAST(SUM(discharges) AS SIGNED) AS discharged\n"
         "    FROM gold.agg_ipd_census_daily\n"
         "    GROUP BY m ORDER BY m DESC LIMIT 12\n"
         ")\n"
         "SELECT m AS `เดือน`, admitted AS `รับใหม่`, discharged AS `จำหน่าย`,\n"
         "    c.occupied_beds AS `ผู้ป่วยในปัจจุบัน`\n"
         "FROM months JOIN gold.agg_ipd_census_daily c ON c.`date` = last_day\n"
         "ORDER BY m",
         "Admissions and discharges per month (bars) and patients still in a bed at month end (line), "
         "for the last 12 months of data.",
         viz={
             "graph.dimensions": ["เดือน"],
             "graph.metrics": ["รับใหม่", "จำหน่าย", "ผู้ป่วยในปัจจุบัน"],
             "graph.x_axis.scale": "ordinal",
             "series_settings": {
                 "รับใหม่": {"display": "bar"}, "จำหน่าย": {"display": "bar"},
                 "ผู้ป่วยในปัจจุบัน": {"display": "line"},
             },
         }, filters=None)

    make("อัตราครองเตียงรายเดือน % (IPD)", "line",
         "SELECT DATE_FORMAT(`date`, '%Y-%m') AS `เดือน`,\n"
         f"    ROUND(100 * SUM(occupied_beds) / ({IPD_BEDS} * COUNT(*)), 1) AS `อัตราครองเตียง`\n"
         f"{census(dated=False)}\n"
         "GROUP BY `เดือน` ORDER BY `เดือน`",
         f"Monthly patient-days over {IPD_BEDS} beds. Follows ปีงบประมาณ only.",
         viz={"graph.dimensions": ["เดือน"], "graph.metrics": ["อัตราครองเตียง"],
              "graph.x_axis.scale": "ordinal"}, filters="fy")
    make("ช่วงจำนวนวันนอน (IPD)", "bar",
         f"{discharged}\n"
         "SELECT CASE WHEN los <= 2 THEN '1-2 วัน' WHEN los <= 5 THEN '3-5 วัน'\n"
         "            WHEN los <= 10 THEN '6-10 วัน' WHEN los <= 14 THEN '11-14 วัน'\n"
         "            ELSE '15 วันขึ้นไป' END AS `ช่วงวันนอน`,\n"
         "    COUNT(*) AS `จำนวนผู้ป่วย`\n"
         "FROM dc GROUP BY `ช่วงวันนอน` ORDER BY MIN(los)",
         "Discharged patients grouped by length of stay.",
         viz={"graph.dimensions": ["ช่วงวันนอน"], "graph.metrics": ["จำนวนผู้ป่วย"],
              "graph.x_axis.scale": "ordinal"})
    make("วันนอนเฉลี่ยแยกตามโรค (IPD)", "table",
         f"{discharged}\n"
         "SELECT COALESCE(diagnosis, '(ไม่ระบุ)') AS `โรค`, COUNT(*) AS `จำนวนจำหน่าย`,\n"
         "    ROUND(AVG(los), 1) AS `วันนอนเฉลี่ย`, MAX(los) AS `วันนอนสูงสุด`\n"
         "FROM dc GROUP BY `โรค` ORDER BY `จำนวนจำหน่าย` DESC",
         "Length of stay by discharge diagnosis.")

    make("ผู้ป่วยในตามกลุ่มอายุ (IPD)", "bar",
         f"{admitted}\n"
         "SELECT age AS `กลุ่มอายุ`, COUNT(DISTINCT hn) AS `จำนวนผู้ป่วย` FROM adm GROUP BY age ORDER BY age",
         "Unique patients admitted in the period, per age band.",
         viz={"graph.dimensions": ["กลุ่มอายุ"], "graph.metrics": ["จำนวนผู้ป่วย"],
              "graph.x_axis.scale": "ordinal"})
    make("ผู้ป่วยในตามเพศ (IPD)", "pie",
         f"{admitted}\n"
         "SELECT CASE x.sex WHEN 'M' THEN 'ชาย' WHEN 'F' THEN 'หญิง' ELSE 'ไม่ทราบ' END AS `เพศ`,\n"
         "    COUNT(DISTINCT a.hn) AS `จำนวนผู้ป่วย`\n"
         "FROM adm a LEFT JOIN gold.dim_patient x ON x.hn = a.hn GROUP BY `เพศ`",
         "Unique patients by sex (dim_patient, taken from the discharge list).")
    make("ผู้ป่วยในตามสิทธิการรักษา (IPD)", "row",
         f"{admitted}\n"
         "SELECT payor AS `สิทธิการรักษา`, COUNT(*) AS `จำนวนครั้ง` FROM adm\n"
         "GROUP BY payor ORDER BY `จำนวนครั้ง` DESC",
         "Admissions by payor.",
         viz={"graph.dimensions": ["สิทธิการรักษา"], "graph.metrics": ["จำนวนครั้ง"]})
    make("ผู้ป่วยในตามสัญชาติ (IPD)", "pie",
         f"{admitted}\n"
         "SELECT nationality AS `สัญชาติ`, COUNT(DISTINCT hn) AS `จำนวนผู้ป่วย` FROM adm GROUP BY nationality",
         "Unique patients by nationality.")
    make("10 อันดับโรคผู้ป่วยใน (IPD)", "table",
         f"{admitted}\n"
         "SELECT icd10 AS `ICD-10`, COALESCE(problem, '(ไม่ระบุ)') AS `โรค`,\n"
         "    COUNT(DISTINCT hn) AS `จำนวนผู้ป่วย`, COUNT(*) AS `จำนวนครั้ง`\n"
         "FROM adm WHERE icd10 IS NOT NULL GROUP BY icd10, problem ORDER BY `จำนวนครั้ง` DESC LIMIT 10",
         "Ten most frequent admission diagnoses.")

    make("สถานะการจำหน่าย (IPD)", "pie",
         f"{discharged}\nSELECT medical_dc AS `สถานะ`, COUNT(*) AS `จำนวน` FROM dc GROUP BY medical_dc",
         "Discharge outcome of patients discharged in the period.")
    make("สถานะการจำหน่ายรายเดือน (IPD)", "bar",
         f"WITH {days(dated=False)}\n"
         "SELECT DATE_FORMAT(x.discharged_date, '%Y-%m') AS `เดือน`, x.medical_dc AS `สถานะ`, COUNT(*) AS `จำนวน`\n"
         "FROM gold.fact_ipd_discharge x JOIN days d ON x.discharged_date = d.d\n"
         "GROUP BY `เดือน`, `สถานะ` ORDER BY `เดือน`, `สถานะ`",
         "Discharge outcome per month. Follows ปีงบประมาณ only.",
         viz={"graph.dimensions": ["เดือน", "สถานะ"], "graph.metrics": ["จำนวน"],
              "graph.x_axis.scale": "ordinal", "stackable.stack_type": "stacked"}, filters="fy")
    make("แนวโน้มกลับมานอนซ้ำรายเดือน (IPD)", "line",
         f"WITH {days(dated=False)},\n"
         "months AS (SELECT DISTINCT DATE_FORMAT(d, '%Y-%m') AS m FROM days)\n"
         "SELECT m AS `เดือน`,\n"
         "    (SELECT COUNT(*) FROM gold.fact_readmit_24hr r WHERE DATE_FORMAT(r.last_discharge_date, '%Y-%m') = m) AS `ใน 24 ชม.`,\n"
         "    (SELECT COUNT(*) FROM gold.fact_readmit_28day r WHERE DATE_FORMAT(r.last_discharge_date, '%Y-%m') = m) AS `ใน 28 วัน`\n"
         "FROM months ORDER BY m",
         "Readmissions per month of the previous discharge. Follows ปีงบประมาณ only.",
         viz={"graph.dimensions": ["เดือน"], "graph.metrics": ["ใน 24 ชม.", "ใน 28 วัน"],
              "graph.x_axis.scale": "ordinal"}, filters="fy")

    monthly = "gold.agg_revenue_monthly"
    ipd_only = "care_type = 'IPD'"
    latest = f"(SELECT MAX(report_month) FROM {monthly} WHERE {ipd_only})"
    table = "gold.fact_revenue_by_payor"
    make("รายได้รวมเดือนล่าสุด (IPD)", "scalar",
         f"SELECT CAST(SUM(total_revenue) AS DECIMAL(14,2)) AS total_revenue FROM {monthly} "
         f"WHERE {ipd_only} AND report_month = {latest}",
         "IPD revenue across every payor in the latest revenue month.", filters=None)
    make("จำนวนผู้ป่วยรวมเดือนล่าสุด (IPD)", "scalar",
         f"SELECT CAST(SUM(patient_count) AS SIGNED) AS total_patients FROM {monthly} "
         f"WHERE {ipd_only} AND report_month = {latest}",
         "Patient count in the latest IPD revenue month.", filters=None)
    make("แนวโน้มรายได้รายเดือน IPD (12 เดือน)", "line",
         f"SELECT report_month, total_revenue FROM {monthly}\n"
         f"WHERE {ipd_only} AND report_month > DATE_SUB({latest}, INTERVAL 12 MONTH)\n"
         "ORDER BY report_month",
         "IPD revenue per month.",
         viz={"graph.dimensions": ["report_month"], "graph.metrics": ["total_revenue"]}, filters=None)
    make("รายได้ IPD แยกตามสิทธิการรักษา รายเดือน", "bar",
         f"SELECT report_month, payor_name, SUM(total_revenue) AS total_revenue FROM {table}\n"
         f"WHERE {ipd_only}\n"
         "GROUP BY report_month, payor_name ORDER BY report_month, payor_name",
         "IPD revenue per month, stacked by payor.",
         viz={"graph.dimensions": ["report_month", "payor_name"], "graph.metrics": ["total_revenue"],
              "stackable.stack_type": "stacked"}, filters=None)
    make("อันดับสิทธิการรักษาตามรายได้ IPD (เดือนนี้เทียบเดือนก่อน)", "table",
         "WITH cur AS (\n"
         f"    SELECT payor_name, SUM(total_revenue) AS revenue FROM {table}\n"
         f"    WHERE {ipd_only} AND report_month = {latest} GROUP BY payor_name\n"
         "),\n"
         "prev AS (\n"
         f"    SELECT payor_name, SUM(total_revenue) AS revenue FROM {table}\n"
         f"    WHERE {ipd_only} AND report_month = DATE_SUB({latest}, INTERVAL 1 MONTH) GROUP BY payor_name\n"
         "),\n"
         "ranked AS (\n"
         "    SELECT c.payor_name, c.revenue AS cur_revenue,\n"
         "        RANK() OVER (ORDER BY c.revenue DESC) AS cur_rank,\n"
         "        RANK() OVER (ORDER BY COALESCE(p.revenue, 0) DESC) AS prev_rank\n"
         "    FROM cur c LEFT JOIN prev p ON p.payor_name = c.payor_name\n"
         ")\n"
         "SELECT payor_name AS `สิทธิการรักษา`, cur_revenue AS `รายได้เดือนนี้`, cur_rank AS `อันดับ`,\n"
         "    CASE WHEN cur_rank < prev_rank THEN CONCAT('▲ +', prev_rank - cur_rank)\n"
         "         WHEN cur_rank > prev_rank THEN CONCAT('▼ -', cur_rank - prev_rank)\n"
         "         ELSE '—' END AS `การเปลี่ยนแปลงอันดับ`\n"
         "FROM ranked ORDER BY cur_rank",
         "Payors ranked by IPD revenue in the latest month, against the month before.", filters=None)


def wire_disease_surveillance_filters(session: str, dashboard_id: int, card_ids_by_name: dict[str, int]) -> None:
    """Adds ปีงบประมาณ AND รหัส 506 as dashboard parameters on
    "เฝ้าระวังโรคติดต่อ", both mapped to the one card with matching tags
    (the filterable 506 trend chart) -- same pattern as wire_opd_filters(),
    trimmed to one card since the ranking table and the 13 trend cards are
    both deliberately always-latest, not fiscal-year-filtered (see their
    own descriptions).

    ปีงบประมาณ MUST carry its own "default" here, not just rely on the
    card's own fiscal_year tag default -- once a dashboard parameter is
    mapped to a tag, the dashboard's (possibly-empty) value entirely
    replaces the tag's default rather than falling back to it, and the
    trend card's SQL uses {{fiscal_year}} unbracketed (required), so an
    unset dashboard filter broke the chart on first load (confirmed:
    "missing required parameters: #{fiscal_year}"). รหัส 506 was
    previously only a plain template-tag widget on the standalone
    question -- Metabase does not surface an unmapped SQL template tag as
    a widget on a dashboard card at all, so it silently disappeared when
    the card was placed on this dashboard; mapping it here is what
    restores it."""
    fy_param_id = str(uuid.uuid4())
    label_param_id = str(uuid.uuid4())
    fy_name = "ปีงบประมาณ"
    label_name = "รหัส 506"
    trend_card_id = card_ids_by_name["แนวโน้มรายสัปดาห์แยกตามรหัส 506"]

    dashboard = api("GET", f"/api/dashboard/{dashboard_id}", session=session)
    new_dashcards = []
    for dc in dashboard["dashcards"]:
        entry = {
            "id": dc["id"], "card_id": dc["card_id"], "dashboard_tab_id": dc.get("dashboard_tab_id"),
            "row": dc["row"], "col": dc["col"], "size_x": dc["size_x"], "size_y": dc["size_y"],
        }
        if dc["card_id"] == trend_card_id:
            entry["parameter_mappings"] = [
                {
                    "parameter_id": fy_param_id, "card_id": dc["card_id"],
                    "target": ["variable", ["template-tag", "fiscal_year"]],
                },
                {
                    "parameter_id": label_param_id, "card_id": dc["card_id"],
                    "target": ["dimension", ["template-tag", "disease_label"], {"stage-number": 0}],
                },
            ]
        new_dashcards.append(entry)

    api(
        "PUT", f"/api/dashboard/{dashboard_id}",
        {
            "dashcards": new_dashcards,
            "tabs": [{"id": t["id"], "name": t["name"], "dashboard_id": dashboard_id} for t in dashboard["tabs"]],
            "parameters": [
                {
                    "id": fy_param_id, "name": fy_name, "slug": urllib.parse.quote(fy_name.strip().lower()),
                    "type": "string/=", "sectionId": "string", "default": "2570",
                    "values_source_type": "static-list",
                    "values_source_config": {"values": OPD_FISCAL_YEARS},
                },
                {
                    "id": label_param_id, "name": label_name, "slug": urllib.parse.quote(label_name.strip().lower()),
                    "type": "string/=", "sectionId": "string",
                },
            ],
        },
        session=session,
    )
    log(f"wired disease-surveillance ปีงบประมาณ + รหัส 506 filters on dashboard {dashboard_id}")


def wire_opd_filters(
    session: str, dashboard_id: int, card_ids_by_name: dict[str, int],
    fy_default: str | None = None, dr_default: str | None = "today",
) -> None:
    """Adds the two shared ปีงบประมาณ/กรองระหว่างวัน dashboard parameters
    and maps them to every card (across every tab) that has a matching
    'fiscal_year'/'date_range' tag. Unlike wire_shared_month_filter()
    (which predates dashboard tabs), this preserves each dashcard's
    `dashboard_tab_id` -- dropping it would silently delete every tab's
    cards from the wrong tab (Metabase's dashboard-update API replaces
    the ENTIRE dashcard/tab set on every PUT, not just the parts you
    mention).

    IMPORTANT constraint discovered the hard way: a card must have AT
    MOST ONE tag of each kind ('fiscal_year', 'date_range'). Mapping
    the SAME dashboard parameter to TWO DIFFERENT tags on one card
    (e.g. an older version of the combined revisit card had both
    'fiscal_year_48' and 'fiscal_year_72') looks fine in the stored
    parameter_mappings and even works when queried directly via
    /api/card/:id/query with an explicitly-constructed parameters list
    -- but Metabase's real dashboard-resolution path (the
    /api/dashboard/:id/dashcard/:id/card/:id/query endpoint the actual
    UI uses) only applies the value to ONE of the two tags, silently
    leaving the other unfiltered. The fix is always to merge such pairs
    into a single shared tag referenced multiple times in the SQL (see
    the combined revisit card and the รายงานรายเดือน payor-summary/
    referral-rate cards), never to map one parameter to two tags.
    """
    fy_param_id = str(uuid.uuid4())
    dr_param_id = str(uuid.uuid4())
    fy_name, dr_name = "ปีงบประมาณ", "กรองระหว่างวัน"

    dashboard = api("GET", f"/api/dashboard/{dashboard_id}", session=session)
    card_id_to_name = {v: k for k, v in card_ids_by_name.items()}

    new_dashcards = []
    for dc in dashboard["dashcards"]:
        entry = {
            "id": dc["id"], "card_id": dc["card_id"], "dashboard_tab_id": dc.get("dashboard_tab_id"),
            "row": dc["row"], "col": dc["col"], "size_x": dc["size_x"], "size_y": dc["size_y"],
        }
        card = api("GET", f"/api/card/{dc['card_id']}", session=session)
        tags = (card.get("dataset_query", {}).get("native", {}) or {}).get("template-tags", {}) or {}
        mappings = []
        if "fiscal_year" in tags:
            mappings.append({
                "parameter_id": fy_param_id, "card_id": dc["card_id"],
                "target": ["variable", ["template-tag", "fiscal_year"]],
            })
        if "date_range" in tags:
            mappings.append({
                "parameter_id": dr_param_id, "card_id": dc["card_id"],
                "target": ["dimension", ["template-tag", "date_range"], {"stage-number": 0}],
            })
        if mappings:
            entry["parameter_mappings"] = mappings
        new_dashcards.append(entry)

    api(
        "PUT", f"/api/dashboard/{dashboard_id}",
        {
            "dashcards": new_dashcards,
            "tabs": [{"id": t["id"], "name": t["name"], "dashboard_id": dashboard_id} for t in dashboard["tabs"]],
            "parameters": [
                {
                    "id": fy_param_id, "name": fy_name, "slug": urllib.parse.quote(fy_name.strip().lower()),
                    "type": "string/=", "sectionId": "string",
                    "values_source_type": "static-list",
                    "values_source_config": {"values": OPD_FISCAL_YEARS},
                    "default": fy_default,
                },
                {
                    "id": dr_param_id, "name": dr_name, "slug": urllib.parse.quote(dr_name.strip().lower()),
                    "type": "date/all-options", "sectionId": "date", "default": dr_default,
                },
            ],
        },
        session=session,
    )
    log(f"wired OPD filters on dashboard {dashboard_id}")


def wire_monthly_report_filters(session: str, dashboard_id: int) -> None:
    """Adds ปีงบประมาณ as a dashboard parameter and maps it to every
    card's 'fiscal_year' tag, if it has one. Deliberately does NOT touch
    เดือน mappings at all -- those are set up by extending the existing
    wire_shared_month_filter() call in main() with every new เดือน-
    tagged card instead, so the two filters' wiring never overwrites
    each other across two separate PUTs. Reads the dashboard fresh so
    it builds on whatever wire_shared_month_filter() already set up.
    """
    fy_param_id = str(uuid.uuid4())
    fy_name = "ปีงบประมาณ"

    dashboard = api("GET", f"/api/dashboard/{dashboard_id}", session=session)

    new_dashcards = []
    for dc in dashboard["dashcards"]:
        entry = {
            "id": dc["id"], "card_id": dc["card_id"], "row": dc["row"], "col": dc["col"],
            "size_x": dc["size_x"], "size_y": dc["size_y"],
        }
        existing_pm = dc.get("parameter_mappings") or []
        card = api("GET", f"/api/card/{dc['card_id']}", session=session)
        tags = (card.get("dataset_query", {}).get("native", {}) or {}).get("template-tags", {}) or {}
        mappings = list(existing_pm)
        if "fiscal_year" in tags:
            mappings.append({
                "parameter_id": fy_param_id, "card_id": dc["card_id"],
                "target": ["variable", ["template-tag", "fiscal_year"]],
            })
        if mappings:
            entry["parameter_mappings"] = mappings
        new_dashcards.append(entry)

    api(
        "PUT", f"/api/dashboard/{dashboard_id}",
        {
            "dashcards": new_dashcards,
            "parameters": dashboard["parameters"] + [{
                "id": fy_param_id, "name": fy_name, "slug": urllib.parse.quote(fy_name.strip().lower()),
                "type": "string/=", "sectionId": "string",
                "values_source_type": "static-list",
                "values_source_config": {"values": OPD_FISCAL_YEARS},
            }],
        },
        session=session,
    )
    log(f"wired ปีงบประมาณ on dashboard {dashboard_id}")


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

    opd_tags, opd_params = build_month_filter("opd_month", get_field_id(session, db_id, "fact_opd_visit", "date"))
    ipd_tags, ipd_params = build_month_filter("ipd_month", get_field_id(session, db_id, "fact_ipd_admission", "date"))
    opd_tags["fiscal_year"] = _fy_tag()
    ipd_tags["fiscal_year"] = _fy_tag()
    card_ids_by_name[ICD10_RANK_OPD_NAME] = create_question(
        session, db_id, ICD10_RANK_OPD_NAME, "table", ICD10_RANK_OPD_SQL,
        "Ranked OPD diagnoses by visit count. Leave the Month filter blank for all-time; "
        "pick a month to rank that month only. ปีงบประมาณ narrows further by fiscal year.",
        template_tags=opd_tags, parameters=opd_params,
    )
    card_ids_by_name[ICD10_RANK_IPD_NAME] = create_question(
        session, db_id, ICD10_RANK_IPD_NAME, "table", ICD10_RANK_IPD_SQL,
        "Ranked IPD (admission) diagnoses by admission count. Leave the Month filter blank for all-time; "
        "pick a month to rank that month only. ปีงบประมาณ narrows further by fiscal year.",
        template_tags=ipd_tags, parameters=ipd_params,
    )
    card_ids_by_name[ICD10_RANK_OPD_3MO_NAME] = create_question(
        session, db_id, ICD10_RANK_OPD_3MO_NAME, "table", ICD10_RANK_OPD_3MO_SQL,
        "Ranked OPD diagnoses over the last 3 full calendar months (excludes the current, still-partial "
        "month). The window is computed from CURDATE() every time this runs, so it rolls forward on its own. "
        "ปีงบประมาณ narrows further by fiscal year.",
        template_tags={"fiscal_year": _fy_tag()},
    )
    card_ids_by_name[ICD10_RANK_IPD_3MO_NAME] = create_question(
        session, db_id, ICD10_RANK_IPD_3MO_NAME, "table", ICD10_RANK_IPD_3MO_SQL,
        "Ranked IPD (admission) diagnoses over the last 3 full calendar months (excludes the current, "
        "still-partial month). The window is computed from CURDATE() every time this runs. ปีงบประมาณ "
        "narrows further by fiscal year.",
        template_tags={"fiscal_year": _fy_tag()},
    )

    build_opd_filterable_questions(session, db_id, card_ids_by_name)
    build_monthly_report_questions(session, db_id, card_ids_by_name)
    build_disease_surveillance_questions(session, db_id, card_ids_by_name)
    build_revenue_questions(session, db_id, card_ids_by_name)
    build_visitor_profile_questions(session, db_id, card_ids_by_name)
    build_ipd_questions(session, db_id, card_ids_by_name)

    def _filter_present(item_list: list) -> list:
        return [
            item for item in item_list
            if isinstance(item, dict)  # virtual text dashcard -- no card lookup, always kept
            or (item[0] if isinstance(item, tuple) else item) in card_ids_by_name
        ]

    homepage_dashboard_id = None
    for dashboard_name, items in DASHBOARDS.items():
        if isinstance(items, dict):
            present_items = {tab_name: _filter_present(tab_items) for tab_name, tab_items in items.items()}
        else:
            present_items = _filter_present(items)
        dashboard_id = create_dashboard(session, dashboard_name, present_items, card_ids_by_name)
        if dashboard_name == "รายงานรายเดือน":
            wire_shared_month_filter(
                session, dashboard_id,
                [
                    (card_ids_by_name[ICD10_RANK_OPD_NAME], "opd_month"),
                    (card_ids_by_name[ICD10_RANK_IPD_NAME], "ipd_month"),
                    (card_ids_by_name["สรุปการให้บริการแยกตามสิทธิการรักษา (รายเดือน)"], "month"),
                    (card_ids_by_name["จำนวนนักศึกษาที่เข้ารับบริการ (รายเดือน)"], "month"),
                    (card_ids_by_name["อัตราการส่งต่อผู้ป่วย (รายเดือน)"], "month"),
                ],
                filter_name="เดือน",
            )
            wire_monthly_report_filters(session, dashboard_id)
        elif dashboard_name == "Dashboard OPD":
            wire_opd_filters(session, dashboard_id, card_ids_by_name)
        elif dashboard_name == "IPD Dashboard":
            # Opens on the current fiscal year: one day of inpatient data is too thin.
            wire_opd_filters(session, dashboard_id, card_ids_by_name, fy_default="2570", dr_default=None)
        elif dashboard_name == "เฝ้าระวังโรคติดต่อ":
            wire_disease_surveillance_filters(session, dashboard_id, card_ids_by_name)
        if dashboard_name == HOMEPAGE_DASHBOARD_NAME:
            homepage_dashboard_id = dashboard_id

    if homepage_dashboard_id is not None:
        set_instance_homepage(session, homepage_dashboard_id)

    staff_password = ensure_staff_user(session)
    if staff_password:
        log(f"staff account ready -- email={STAFF_EMAIL} password={staff_password} "
            f"(shown once; it is not stored anywhere by this script -- save it now)")

    log("done -- open http://localhost:3000 and sign in as the admin user to see the dashboards")


if __name__ == "__main__":
    main()
