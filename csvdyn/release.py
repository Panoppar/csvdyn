"""The single chokepoint between "policy-approved output" and "output that
exists on disk" (spec 3.6). Phase 2 (future upload) will consume only the
ReleasedOutput object this module returns -- never an arbitrary path --
so an upload step can be added later without touching the write path or
the GUI. No upload code exists anywhere in this module or elsewhere in
Phase 1.
"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

from .output_writer import WrittenFiles, sha256_file


@dataclass(frozen=True)
class ReleasedOutput:
    """Proof that a file was written AFTER passing every policy check.
    Phase 2's upload step (not implemented here) will take this object,
    not a path string, as its only input.
    """

    processed_csv_path: Path
    manifest_json_path: Path
    rejects_csv_path: Path | None
    processed_csv_sha256: str
    rows_in: int
    rows_out: int
    rows_rejected: int
    rule_name: str


def release_output(
    written: WrittenFiles,
    rule_name: str,
    rows_in: int,
    rows_out: int,
    rows_rejected: int,
) -> ReleasedOutput:
    """Called ONLY after run_all_checks(...) has returned success AND the
    files have actually been written atomically. Computes the final sha256
    of the file as it sits on disk (not the in-memory bytes) so the
    returned object is a statement about what is really in the output
    folder right now.
    """
    final_sha256 = sha256_file(written.processed_csv)
    return ReleasedOutput(
        processed_csv_path=written.processed_csv,
        manifest_json_path=written.manifest_json,
        rejects_csv_path=written.rejects_csv,
        processed_csv_sha256=final_sha256,
        rows_in=rows_in,
        rows_out=rows_out,
        rows_rejected=rows_rejected,
        rule_name=rule_name,
    )
