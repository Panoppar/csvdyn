"""Spec section 6: a rule that does not hash every must_hash column must
produce zero output files, no matter what."""

from pathlib import Path

from csvdyn.config import ColumnRule, Policy, Rule, RuleSet
from csvdyn.controller import process_file
from csvdyn.hashing import DEFAULT_PARAMS


def test_rule_missing_required_hash_writes_no_files(tmp_path: Path):
    csv_path = tmp_path / "input.csv"
    csv_path.write_text("hn,status\nHN00001,ok\n", encoding="utf-8")

    unsafe_rule = Rule(
        name="unsafe",
        description="unsafe",
        header=["hn", "status"],
        must_hash=["hn"],
        columns=[
            ColumnRule(source="hn", target="hn", action="keep"),  # BUG: should be "hash"
            ColumnRule(source="status", target="status", action="keep"),
        ],
    )
    ruleset = RuleSet(
        policy=Policy(max_reject_ratio=0.05, salt_label="v1", unknown_columns="drop"),
        rules=[unsafe_rule],
        argon2=DEFAULT_PARAMS,
        config_version="test",
    )

    out_dir = tmp_path / "out"
    outcome = process_file(csv_path, ruleset, output_dir=out_dir)

    assert not outcome.success
    assert not out_dir.exists() or list(out_dir.iterdir()) == []
