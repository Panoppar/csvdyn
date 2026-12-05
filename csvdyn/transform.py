"""Row-level transform: cut/format/hash columns per the matched Rule.

Never logs or raises with cell values in the message -- callers must only
surface row numbers, column names and short reason codes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .age_groups import age_to_group
from .config import ColumnRule, Policy, Rule
from .hashing import Argon2Params, hash_value_deterministic, hash_value_sha256


@dataclass
class RejectRecord:
    row_number: int  # 1-based, header excluded
    column: str
    reason_code: str  # short machine code, no cell values


@dataclass
class TransformResult:
    out_rows: list[dict[str, str]]
    rejects: list[RejectRecord]
    rows_in: int

    @property
    def rows_out(self) -> int:
        return len(self.out_rows)

    @property
    def rows_rejected(self) -> int:
        return len(self.rejects)


REASON_BAD_DATE = "E-ROW-DATE"
REASON_MISSING_COLUMN = "E-ROW-COL"
REASON_BAD_AGE = "E-ROW-AGE"
REASON_BAD_AGE_SEX = "E-ROW-AGESEX"


def _transform_cell(
    value: str,
    col: ColumnRule,
    policy: Policy,
) -> tuple[str | None, str | None]:
    """Returns (output_value, reject_reason). reject_reason is None on success."""
    value = value if value is not None else ""

    if col.action == "keep":
        return value, None

    if col.action == "drop":
        return None, None

    if col.action == "hash":
        if value.strip() == "":
            return "", None
        if col.mode == "sha256":
            # Plain SHA-256, no salt -- used only for VN/AN visit
            # identifiers, by explicit request. See hashing.py.
            digest = hash_value_sha256(value.strip())
        else:
            digest = hash_value_deterministic(
                value=value.strip(),
                column_name=col.target,
                salt_label=policy.salt_label,
            )
        return digest, None

    if col.action == "format_date":
        if value.strip() == "":
            return "", None
        for fmt in col.input_formats:
            try:
                parsed = datetime.strptime(value.strip(), fmt)
                return parsed.strftime(col.output_format or "%Y-%m-%d"), None
            except ValueError:
                continue
        return None, REASON_BAD_DATE

    if col.action == "age_group":
        if value.strip() == "":
            return "", None
        label = age_to_group(value)
        if label is None:
            return None, REASON_BAD_AGE
        return label, None

    raise ValueError(f"unknown column action: {col.action}")


def _split_age_sex(value: str) -> tuple[dict[str, str] | None, str | None]:
    """Parses a combined "Age/Sex" cell (e.g. "45/M") into two separate
    output values: age_groups-bucketed age, and sex kept as-is. Assumes
    "<age>/<sex>" ordering -- if a source file actually uses a different
    order or separator, this needs updating (see SECURITY.md A13).
    """
    value = value.strip()
    if value == "":
        return {"age": "", "sex": ""}, None
    if "/" not in value:
        return None, REASON_BAD_AGE_SEX
    age_part, _, sex_part = value.partition("/")
    label = age_to_group(age_part)
    if label is None:
        return None, REASON_BAD_AGE_SEX
    return {"age": label, "sex": sex_part.strip()}, None


def apply_rule(
    rows: list[dict[str, str]],
    rule: Rule,
    policy: Policy,
) -> TransformResult:
    out_rows: list[dict[str, str]] = []
    rejects: list[RejectRecord] = []

    # Map normalized source header -> actual header key in the row dict,
    # since the incoming CSV header casing/spacing may vary slightly.
    source_lookup: dict[str, str] = {}
    if rows:
        for key in rows[0].keys():
            source_lookup[key.strip().lower()] = key

    for i, row in enumerate(rows, start=1):
        out_row: dict[str, str] = {}
        row_failed = False
        for col in rule.columns:
            actual_key = source_lookup.get(col.source.strip().lower())
            if actual_key is None:
                rejects.append(RejectRecord(row_number=i, column=col.source, reason_code=REASON_MISSING_COLUMN))
                row_failed = True
                break
            raw_value = row.get(actual_key, "")

            if col.action == "split_age_sex":
                values, reason = _split_age_sex(raw_value)
                if reason is not None:
                    rejects.append(RejectRecord(row_number=i, column=col.target, reason_code=reason))
                    row_failed = True
                    break
                out_row.update(values)
                continue

            new_value, reason = _transform_cell(raw_value, col, policy)
            if reason is not None:
                rejects.append(RejectRecord(row_number=i, column=col.target, reason_code=reason))
                row_failed = True
                break
            if col.action != "drop":
                out_row[col.target] = new_value or ""
        if not row_failed:
            out_rows.append(out_row)

    return TransformResult(out_rows=out_rows, rejects=rejects, rows_in=len(rows))
