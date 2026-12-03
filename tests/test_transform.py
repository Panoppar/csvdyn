from csvdyn.config import load_ruleset
from csvdyn.hashing import is_valid_hash_or_empty
from csvdyn.transform import apply_rule

HEADER = ["no.", "date", "time", "hn", "gender", "age", "name", "phone", "nok phone", "nok name", "status", "comment"]


def _row(**overrides):
    base = {
        "no.": "1",
        "date": "2026-01-05",
        "time": "09:00",
        "hn": "HN00001",
        "gender": "M",
        "age": "45",
        "name": "สมชาย ใจดี",
        "phone": "0811111111",
        "nok phone": "0822222222",
        "nok name": "สมหญิง ใจดี",
        "status": "confirmed",
        "comment": "หมายเหตุลับ",
    }
    base.update(overrides)
    return base


def test_must_hash_columns_are_hashed_not_plaintext():
    rs = load_ruleset()
    rule = rs.match(HEADER)
    result = apply_rule([_row()], rule, rs.policy)
    assert result.rows_out == 1
    out = result.out_rows[0]
    for col in ("hn", "name", "phone", "nok_phone", "nok_name"):
        assert is_valid_hash_or_empty(out[col])
        assert out[col] != ""


def test_comment_column_is_dropped():
    rs = load_ruleset()
    rule = rs.match(HEADER)
    result = apply_rule([_row()], rule, rs.policy)
    assert "comment" not in result.out_rows[0]


def test_empty_hash_column_stays_empty():
    rs = load_ruleset()
    rule = rs.match(HEADER)
    result = apply_rule([_row(**{"nok phone": "", "nok name": ""})], rule, rs.policy)
    assert result.out_rows[0]["nok_phone"] == ""
    assert result.out_rows[0]["nok_name"] == ""


def test_invalid_date_is_rejected_not_crashed():
    rs = load_ruleset()
    rule = rs.match(HEADER)
    result = apply_rule([_row(date="not-a-date")], rule, rs.policy)
    assert result.rows_out == 0
    assert result.rows_rejected == 1
    assert result.rejects[0].column == "date"


def test_date_reformatting():
    rs = load_ruleset()
    rule = rs.match(HEADER)
    result = apply_rule([_row(date="05/01/2026")], rule, rs.policy)
    assert result.out_rows[0]["date"] == "2026-01-05"
