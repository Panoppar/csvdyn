"""MySQL connection helper for the pipeline service."""

from __future__ import annotations

import os

import pymysql
import pymysql.cursors


def connect(database: str | None = None):
    return pymysql.connect(
        host=os.environ["MYSQL_HOST"],
        port=int(os.environ.get("MYSQL_PORT", "3306")),
        user=os.environ["PIPELINE_DB_USER"],
        password=os.environ["PIPELINE_DB_PASSWORD"],
        database=database,
        charset="utf8mb4",
        cursorclass=pymysql.cursors.DictCursor,
        autocommit=True,
    )


def run_statements(conn, statements: list[str]) -> None:
    with conn.cursor() as cur:
        for stmt in statements:
            cur.execute(stmt)


def _strip_sql_comments(sql_text: str) -> str:
    """Strips '-- ...' line comments before splitting on ';' -- a
    semicolon inside a comment (e.g. explaining "table A has a VN;
    table B only has HN") must never be treated as a statement
    terminator. Line-by-line is enough for our own hand-written files,
    which have no block comments or string literals containing '--'.
    """
    lines = []
    for line in sql_text.splitlines():
        comment_at = line.find("--")
        lines.append(line[:comment_at] if comment_at != -1 else line)
    return "\n".join(lines)


def run_sql_file(conn, path: str) -> None:
    with open(path, encoding="utf-8") as f:
        sql_text = f.read()
    # Naive split on ';' at end of statement -- fine for our own
    # hand-written, semicolon-terminated SQL files with no stored
    # procedures or embedded semicolons in string literals.
    statements = [s.strip() for s in _strip_sql_comments(sql_text).split(";") if s.strip()]
    run_statements(conn, statements)
