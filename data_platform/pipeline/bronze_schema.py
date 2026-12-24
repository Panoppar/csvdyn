"""Generates bronze.* CREATE TABLE statements directly from
config/rules.yaml via the real csvdyn.config module -- the bronze schema
is never hand-maintained separately from the rule definitions that
produced the CSVs in the first place, so the two can't drift apart.

Bronze is intentionally untyped (every rule column is VARCHAR): bronze's
job is to land exactly what was in the de-identified CSV, unmodified,
for traceability. Typing/cleaning happens in silver.
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, "/app")  # see docker-compose volume mount: ../csvdyn -> /app/csvdyn

from csvdyn.config import RuleSet, load_ruleset  # noqa: E402

METADATA_COLUMNS = """
    _bronze_id BIGINT AUTO_INCREMENT PRIMARY KEY,
    _object_key VARCHAR(512) NOT NULL,
    _source_filename VARCHAR(255) NOT NULL,
    _source_sha256 CHAR(64) NOT NULL,
    _output_sha256 CHAR(64) NOT NULL,
    _config_version VARCHAR(32) NOT NULL,
    _hash_scheme_version VARCHAR(64) NOT NULL,
    _program_version VARCHAR(32) NOT NULL,
    _rows_in INT NOT NULL,
    _rows_out INT NOT NULL,
    _rows_rejected INT NOT NULL,
    _manifest_timestamp VARCHAR(32) NOT NULL,
    _ingested_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP,
    _row_num INT NOT NULL,
    _report_month DATE NULL
"""


def _sql_column_name(target: str) -> str:
    """rule target names are already snake_case and SQL-safe (see
    config/rules.yaml); 'no' is a reserved-ish word in some contexts but
    not in MySQL, so no escaping needed beyond backticks for safety."""
    return f"`{target}`"


def bronze_table_name(rule_name: str) -> str:
    return f"bronze.`{rule_name}`"


def generate_bronze_ddl(ruleset: RuleSet) -> list[str]:
    statements = []
    for rule in ruleset.rules:
        columns_sql = ",\n    ".join(f"{_sql_column_name(c)} VARCHAR(512)" for c in rule.output_columns())
        ddl = f"""CREATE TABLE IF NOT EXISTS {bronze_table_name(rule.name)} (
    {columns_sql},
    {METADATA_COLUMNS.strip()},
    UNIQUE KEY uq_output_row (_output_sha256, _row_num)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;"""
        statements.append(ddl)

    statements.append("""CREATE TABLE IF NOT EXISTS bronze.ingestion_log (
    id BIGINT AUTO_INCREMENT PRIMARY KEY,
    object_key VARCHAR(512) NOT NULL,
    rule_name VARCHAR(128) NOT NULL,
    source_filename VARCHAR(255) NOT NULL,
    source_sha256 CHAR(64) NOT NULL,
    output_sha256 CHAR(64) NOT NULL UNIQUE,
    rows_in INT NOT NULL,
    rows_out INT NOT NULL,
    rows_rejected INT NOT NULL,
    ingested_at DATETIME NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;""")
    return statements


if __name__ == "__main__":
    rs = load_ruleset(Path("/app/config/rules.yaml"))
    for stmt in generate_bronze_ddl(rs):
        print(stmt)
        print()
