"""Exercises action: age_group and action: split_age_sex through the real
transform pipeline (apply_rule), not just the age_groups helper directly.
"""

from csvdyn.config import load_ruleset
from csvdyn.transform import REASON_BAD_AGE, REASON_BAD_AGE_SEX, apply_rule

RULESET = load_ruleset()


def test_appointment_list_age_is_bucketed_not_raw():
    rule = RULESET.match(
        ["no.", "date", "time", "hn", "gender", "age", "name", "phone", "nok phone", "nok name", "status", "comment"]
    )
    row = {
        "no.": "1", "date": "2026-01-05", "time": "09:00", "hn": "HN00001", "gender": "M",
        "age": "7", "name": "x", "phone": "x", "nok phone": "", "nok name": "", "status": "ok", "comment": "",
    }
    result = apply_rule([row], rule, RULESET.policy)
    assert result.rows_rejected == 0
    assert result.out_rows[0]["age"] == "05-09"


def test_invalid_age_rejects_the_row():
    rule = RULESET.match(
        ["no.", "date", "time", "hn", "gender", "age", "name", "phone", "nok phone", "nok name", "status", "comment"]
    )
    row = {
        "no.": "1", "date": "2026-01-05", "time": "09:00", "hn": "HN00001", "gender": "M",
        "age": "not-an-age", "name": "x", "phone": "x", "nok phone": "", "nok name": "", "status": "ok", "comment": "",
    }
    result = apply_rule([row], rule, RULESET.policy)
    assert result.rows_out == 0
    assert result.rows_rejected == 1
    assert result.rejects[0].reason_code == REASON_BAD_AGE


def test_empty_age_stays_empty_not_rejected():
    rule = RULESET.match(
        ["no.", "date", "time", "hn", "gender", "age", "name", "phone", "nok phone", "nok name", "status", "comment"]
    )
    row = {
        "no.": "1", "date": "2026-01-05", "time": "09:00", "hn": "HN00001", "gender": "M",
        "age": "", "name": "x", "phone": "x", "nok phone": "", "nok name": "", "status": "ok", "comment": "",
    }
    result = apply_rule([row], rule, RULESET.policy)
    assert result.rows_rejected == 0
    assert result.out_rows[0]["age"] == ""


DISCHARGED_HEADER = [
    "No.", "Admitted Date", "Bed", "HN", "AN", "Patient Name", "Age/Sex", "Patient Contact",
    "Careprovider", "Medical D/C", "Discharged Date", "LOS", "Diagnosis",
]


def _discharged_row(age_sex):
    return {
        "No.": "1", "Admitted Date": "2026-01-01", "Bed": "B1", "HN": "HN00001", "AN": "AN00001",
        "Patient Name": "x", "Age/Sex": age_sex, "Patient Contact": "x", "Careprovider": "x",
        "Medical D/C": "recovered", "Discharged Date": "2026-01-05", "LOS": "4", "Diagnosis": "J00",
    }


def test_age_sex_is_split_into_two_columns():
    rule = RULESET.match(DISCHARGED_HEADER)
    result = apply_rule([_discharged_row("7/F")], rule, RULESET.policy)
    assert result.rows_rejected == 0
    out = result.out_rows[0]
    assert out["age"] == "05-09"
    assert out["sex"] == "F"
    assert "age_sex" not in out  # the combined field itself never appears in output


def test_age_sex_missing_slash_is_rejected():
    rule = RULESET.match(DISCHARGED_HEADER)
    result = apply_rule([_discharged_row("45M")], rule, RULESET.policy)
    assert result.rows_out == 0
    assert result.rejects[0].reason_code == REASON_BAD_AGE_SEX


def test_age_sex_empty_value_stays_empty_both_sides():
    rule = RULESET.match(DISCHARGED_HEADER)
    result = apply_rule([_discharged_row("")], rule, RULESET.policy)
    assert result.rows_rejected == 0
    out = result.out_rows[0]
    assert out["age"] == ""
    assert out["sex"] == ""
