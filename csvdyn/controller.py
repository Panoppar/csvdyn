"""Orchestrates one file end-to-end: read -> match rule -> transform ->
policy check -> atomic write -> release. Contains NO Tkinter / UI code, so
it can be unit-tested headlessly and reused by any future front-end.

This is the "controller" half of the controller/presenter split required
by spec 3.6. gui.py is the "presenter" half: it only renders
ProcessOutcome / PreviewResult objects and never touches csv/hash/policy
logic directly.
"""

from __future__ import annotations

import csv
import io
from dataclasses import dataclass
from pathlib import Path

from .config import RuleSet
from .hashing import HASH_SCHEME_VERSION
from .history import ConversionHistory
from .logging_setup import log_event
from .output_writer import (
    WrittenFiles,
    build_output_stem,
    cleanup_path,
    sha256_bytes,
    sha256_file,
    write_csv_no_bom,
    write_outputs_atomic,
)
from .policy import PolicyCheckResult, run_all_checks
from .release import ReleasedOutput, release_output
from .transform import TransformResult, apply_rule

DEFAULT_OUTPUT_DIR_ENV_FALLBACK = "Documents/csvdyn_output"


def default_output_dir() -> Path:
    from .settings import load_output_dir

    return load_output_dir()


def read_csv_rows(path: Path) -> tuple[list[str], list[dict[str, str]]]:
    with open(path, "rb") as f:
        raw = f.read()
    text = raw.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))
    header = reader.fieldnames or []
    rows = list(reader)
    return list(header), rows


@dataclass
class PreviewResult:
    """What the GUI shows BEFORE the user clicks the transform button:
    the detected rule and a post-transform preview only. Never raw data.
    """

    matched: bool
    rule_name: str | None
    preview_rows: list[dict[str, str]]  # already hashed/formatted
    error_code: str | None = None
    error_message_th: str | None = None
    already_processed_before: bool = False


@dataclass
class ProcessOutcome:
    success: bool
    error_code: str | None = None
    error_message_th: str | None = None
    rows_in: int = 0
    rows_out: int = 0
    rows_rejected: int = 0
    released: ReleasedOutput | None = None


ERR_UNREADABLE = "E-IO-01"

_TH_UNREADABLE = "ไม่สามารถอ่านไฟล์นี้ได้ กรุณาตรวจสอบว่าเป็นไฟล์ CSV ที่ถูกต้อง"


def build_preview(path: Path, ruleset: RuleSet, history: ConversionHistory | None = None) -> PreviewResult:
    try:
        header, rows = read_csv_rows(path)
    except OSError:
        return PreviewResult(
            matched=False, rule_name=None, preview_rows=[], error_code=ERR_UNREADABLE, error_message_th=_TH_UNREADABLE
        )

    rule = ruleset.match(header, filename=path.name)
    if rule is None:
        from .policy import ERR_NO_RULE, _TH_MESSAGES

        return PreviewResult(
            matched=False,
            rule_name=None,
            preview_rows=[],
            error_code=ERR_NO_RULE,
            error_message_th=_TH_MESSAGES[ERR_NO_RULE],
        )

    preview_input = rows[:5]
    result = apply_rule(preview_input, rule, ruleset.policy)

    already_seen = False
    if history is not None:
        try:
            source_sha256 = sha256_file(path)
            already_seen = history.was_previously_processed(source_sha256) is not None
        except OSError:
            already_seen = False

    return PreviewResult(
        matched=True,
        rule_name=rule.name,
        preview_rows=result.out_rows,
        already_processed_before=already_seen,
    )


def process_file(
    path: Path,
    ruleset: RuleSet,
    output_dir: Path | None = None,
    history: ConversionHistory | None = None,
    log_filenames: bool = False,
) -> ProcessOutcome:
    """Full pipeline for one file. Writes nothing unless every policy
    check passes. Cleans up any temp state on failure.
    """
    output_dir = output_dir or default_output_dir()

    try:
        header, rows = read_csv_rows(path)
        source_bytes = path.read_bytes()
    except OSError:
        log_event("process_failed", status="error", error_code=ERR_UNREADABLE, log_filenames=log_filenames)
        return ProcessOutcome(success=False, error_code=ERR_UNREADABLE, error_message_th=_TH_UNREADABLE)

    source_sha256 = sha256_bytes(source_bytes)

    rule = ruleset.match(header, filename=path.name)
    if rule is None:
        from .policy import ERR_NO_RULE, _TH_MESSAGES

        log_event(
            "process_failed",
            source_sha256=source_sha256,
            status="error",
            error_code=ERR_NO_RULE,
            log_filenames=log_filenames,
            filename=path.name,
        )
        if history is not None:
            history.record(source_sha256, status="failed", source_filename=path.name, log_filenames=log_filenames)
        return ProcessOutcome(success=False, error_code=ERR_NO_RULE, error_message_th=_TH_MESSAGES[ERR_NO_RULE])

    result: TransformResult = apply_rule(rows, rule, ruleset.policy)

    check: PolicyCheckResult = run_all_checks(
        rule=rule, policy=ruleset.policy, result=result, hash_len=ruleset.argon2.hash_len
    )
    if not check.ok:
        log_event(
            "process_failed",
            source_sha256=source_sha256,
            rule_name=rule.name,
            rows_in=result.rows_in,
            rows_rejected=result.rows_rejected,
            status="policy_rejected",
            error_code=check.error_code,
            log_filenames=log_filenames,
            filename=path.name,
        )
        if history is not None:
            history.record(source_sha256, status="failed", source_filename=path.name, log_filenames=log_filenames)
        return ProcessOutcome(
            success=False,
            error_code=check.error_code,
            error_message_th=check.error_message_th,
            rows_in=result.rows_in,
            rows_rejected=result.rows_rejected,
        )

    columns = rule.output_columns()
    csv_bytes = write_csv_no_bom(result.out_rows, columns)
    output_sha256 = sha256_bytes(csv_bytes)
    stem = build_output_stem(path, source_sha256)

    manifest = {
        # The manifest's mandatory field list (spec 3.2) includes the
        # source filename; this is independent of the log_filenames
        # setting, which only controls what goes into the *log file*.
        "source_filename": path.name,
        "source_sha256": source_sha256,
        "output_sha256": output_sha256,
        "rule": rule.name,
        "config_version": ruleset.config_version,
        "hash_scheme_version": HASH_SCHEME_VERSION,
        "argon2": ruleset.argon2.as_manifest_dict(),
        "salt_label": ruleset.policy.salt_label,
        "rows_in": result.rows_in,
        "rows_out": result.rows_out,
        "rows_rejected": result.rows_rejected,
        "timestamp": __import__("time").strftime("%Y-%m-%dT%H:%M:%S"),
        "program_version": __import__("csvdyn").__version__,
    }

    written: WrittenFiles | None = None
    try:
        written = write_outputs_atomic(output_dir, stem, csv_bytes, manifest, result.rejects)
    except OSError:
        if written is not None:
            cleanup_path(written.processed_csv)
            cleanup_path(written.manifest_json)
            if written.rejects_csv:
                cleanup_path(written.rejects_csv)
        log_event(
            "process_failed",
            source_sha256=source_sha256,
            rule_name=rule.name,
            status="error",
            error_code="E-IO-02",
            log_filenames=log_filenames,
            filename=path.name,
        )
        return ProcessOutcome(
            success=False, error_code="E-IO-02", error_message_th="ไม่สามารถบันทึกไฟล์ผลลัพธ์ได้ กรุณาลองใหม่"
        )

    released = release_output(
        written=written,
        rule_name=rule.name,
        rows_in=result.rows_in,
        rows_out=result.rows_out,
        rows_rejected=result.rows_rejected,
    )

    log_event(
        "process_succeeded",
        source_sha256=source_sha256,
        rule_name=rule.name,
        rows_in=result.rows_in,
        rows_out=result.rows_out,
        rows_rejected=result.rows_rejected,
        status="success",
        log_filenames=log_filenames,
        filename=path.name,
    )
    if history is not None:
        history.record(source_sha256, status="success", source_filename=path.name, log_filenames=log_filenames)

    return ProcessOutcome(
        success=True,
        rows_in=result.rows_in,
        rows_out=result.rows_out,
        rows_rejected=result.rows_rejected,
        released=released,
    )
