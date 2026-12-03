from csvdyn.config import ColumnRule, Policy, Rule
from csvdyn.policy import (
    ERR_MISSING_HASH_COLUMN,
    ERR_PLAINTEXT_LEAK,
    ERR_REJECT_RATIO,
    ERR_UNKNOWN_COLUMNS,
    run_all_checks,
)
from csvdyn.transform import RejectRecord, TransformResult

POLICY = Policy(must_hash=["hn"], max_reject_ratio=0.05, salt_label="v1", unknown_columns="drop")

GOOD_RULE = Rule(
    name="r",
    description="r",
    header=["hn", "status"],
    columns=[
        ColumnRule(source="hn", target="hn", action="hash", mode="deterministic"),
        ColumnRule(source="status", target="status", action="keep"),
    ],
)

BAD_RULE_NO_HASH = Rule(
    name="r2",
    description="r2",
    header=["hn", "status"],
    columns=[
        ColumnRule(source="hn", target="hn", action="keep"),
        ColumnRule(source="status", target="status", action="keep"),
    ],
)

HASH_64 = "a" * 64


def test_passes_when_everything_is_hashed_and_within_ratio():
    result = TransformResult(out_rows=[{"hn": HASH_64, "status": "ok"}], rejects=[], rows_in=1)
    outcome = run_all_checks(GOOD_RULE, POLICY, result, hash_len=32)
    assert outcome.ok


def test_fails_when_rule_does_not_hash_a_required_column():
    result = TransformResult(out_rows=[{"hn": "plaintext-hn", "status": "ok"}], rejects=[], rows_in=1)
    outcome = run_all_checks(BAD_RULE_NO_HASH, POLICY, result, hash_len=32)
    assert not outcome.ok
    assert outcome.error_code == ERR_MISSING_HASH_COLUMN


def test_fails_on_plaintext_leak_even_if_rule_declares_hash():
    # Simulates a bug where the rule says "hash" but the value slipped
    # through unhashed -- the gate must catch this independently.
    result = TransformResult(out_rows=[{"hn": "HN00001", "status": "ok"}], rejects=[], rows_in=1)
    outcome = run_all_checks(GOOD_RULE, POLICY, result, hash_len=32)
    assert not outcome.ok
    assert outcome.error_code == ERR_PLAINTEXT_LEAK


def test_fails_when_reject_ratio_exceeds_threshold():
    result = TransformResult(
        out_rows=[{"hn": HASH_64, "status": "ok"}],
        rejects=[RejectRecord(row_number=i, column="date", reason_code="E-ROW-DATE") for i in range(10)],
        rows_in=11,
    )
    outcome = run_all_checks(GOOD_RULE, POLICY, result, hash_len=32)
    assert not outcome.ok
    assert outcome.error_code == ERR_REJECT_RATIO


def test_fails_when_output_has_unknown_column():
    result = TransformResult(out_rows=[{"hn": HASH_64, "status": "ok", "extra": "x"}], rejects=[], rows_in=1)
    outcome = run_all_checks(GOOD_RULE, POLICY, result, hash_len=32)
    assert not outcome.ok
    assert outcome.error_code == ERR_UNKNOWN_COLUMNS


def test_empty_hash_column_value_is_allowed():
    result = TransformResult(out_rows=[{"hn": "", "status": "ok"}], rejects=[], rows_in=1)
    outcome = run_all_checks(GOOD_RULE, POLICY, result, hash_len=32)
    assert outcome.ok
