"""Policy gate: every check in spec section 3.1 must pass before a single
byte of output is written. On failure: zero output files, a short error
code, and a Thai message for the end user. Technical detail stays in logs.
"""

from __future__ import annotations

from dataclasses import dataclass

from .config import Policy, Rule
from .hashing import is_valid_hash_or_empty
from .transform import TransformResult

ERR_NO_RULE = "E-POL-01"
ERR_MISSING_HASH_COLUMN = "E-POL-02"
ERR_PLAINTEXT_LEAK = "E-POL-03"
ERR_REJECT_RATIO = "E-POL-04"
ERR_UNKNOWN_COLUMNS = "E-POL-05"

_TH_MESSAGES = {
    ERR_NO_RULE: "ไม่พบรูปแบบไฟล์ที่ตรงกัน จึงไม่สามารถแปลงไฟล์นี้ได้",
    ERR_MISSING_HASH_COLUMN: "รูปแบบไฟล์นี้ไม่ได้ตั้งค่าการเข้ารหัสให้ครบทุกช่องที่ต้องป้องกัน จึงไม่แปลงไฟล์",
    ERR_PLAINTEXT_LEAK: "ตรวจพบข้อมูลที่ยังไม่ถูกเข้ารหัสในผลลัพธ์ จึงไม่บันทึกไฟล์เพื่อความปลอดภัย",
    ERR_REJECT_RATIO: "มีจำนวนแถวที่มีปัญหาเกินกว่าที่กำหนด กรุณาตรวจสอบไฟล์ต้นฉบับ",
    ERR_UNKNOWN_COLUMNS: "ไฟล์ผลลัพธ์มีคอลัมน์ที่ไม่ได้รับอนุญาต จึงไม่บันทึกไฟล์",
}


@dataclass
class PolicyCheckResult:
    ok: bool
    error_code: str | None = None
    error_message_th: str | None = None

    @staticmethod
    def failure(code: str) -> "PolicyCheckResult":
        return PolicyCheckResult(ok=False, error_code=code, error_message_th=_TH_MESSAGES[code])

    @staticmethod
    def success() -> "PolicyCheckResult":
        return PolicyCheckResult(ok=True)


def check_rule_has_required_hashing(rule: Rule, policy: Policy) -> PolicyCheckResult:
    hashed_targets = {c.target for c in rule.columns if c.action == "hash"}
    missing = [m for m in policy.must_hash if m in rule.output_columns() and m not in hashed_targets]
    # A must_hash column that the rule doesn't emit at all is also missing protection.
    missing += [m for m in policy.must_hash if m not in rule.output_columns() and m not in hashed_targets and m not in missing]
    if missing:
        return PolicyCheckResult.failure(ERR_MISSING_HASH_COLUMN)
    return PolicyCheckResult.success()


def check_no_plaintext_leak(result: TransformResult, policy: Policy, hash_len: int) -> PolicyCheckResult:
    for row in result.out_rows:
        for col_name in policy.must_hash:
            if col_name not in row:
                continue
            if not is_valid_hash_or_empty(row[col_name], hash_len=hash_len):
                return PolicyCheckResult.failure(ERR_PLAINTEXT_LEAK)
    return PolicyCheckResult.success()


def check_reject_ratio(result: TransformResult, policy: Policy) -> PolicyCheckResult:
    if result.rows_in == 0:
        return PolicyCheckResult.success()
    ratio = result.rows_rejected / result.rows_in
    if ratio > policy.max_reject_ratio:
        return PolicyCheckResult.failure(ERR_REJECT_RATIO)
    return PolicyCheckResult.success()


def check_no_unknown_columns(result: TransformResult, rule: Rule) -> PolicyCheckResult:
    expected = set(rule.output_columns())
    for row in result.out_rows:
        if set(row.keys()) - expected:
            return PolicyCheckResult.failure(ERR_UNKNOWN_COLUMNS)
    return PolicyCheckResult.success()


def run_all_checks(
    rule: Rule,
    policy: Policy,
    result: TransformResult,
    hash_len: int,
) -> PolicyCheckResult:
    """Runs every policy-check step in order; stops at the first failure."""
    for check in (
        lambda: check_rule_has_required_hashing(rule, policy),
        lambda: check_no_plaintext_leak(result, policy, hash_len),
        lambda: check_reject_ratio(result, policy),
        lambda: check_no_unknown_columns(result, rule),
    ):
        outcome = check()
        if not outcome.ok:
            return outcome
    return PolicyCheckResult.success()
