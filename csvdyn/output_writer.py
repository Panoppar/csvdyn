"""Atomic, collision-safe writes of *.processed.csv, *.manifest.json and
*.rejects.csv into the output folder. Nothing partial is ever left behind:
every file is written to a temp path in the same folder, then os.replace'd
into place, which is atomic on both Windows and POSIX for same-volume
renames.
"""

from __future__ import annotations

import csv
import hashlib
import json
import os
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path

from .transform import RejectRecord


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def build_output_stem(source_path: Path, source_sha256: str) -> str:
    timestamp = time.strftime("%Y%m%d-%H%M%S")
    short_hash = source_sha256[:12]
    stem = source_path.stem
    return f"{timestamp}_{short_hash}_{stem}"


def unique_path(output_dir: Path, filename: str) -> Path:
    """Never overwrites an existing file; appends -1, -2, ... if needed."""
    candidate = output_dir / filename
    if not candidate.exists():
        return candidate
    stem_parts = filename.split(".", 1)
    base = stem_parts[0]
    rest = "." + stem_parts[1] if len(stem_parts) > 1 else ""
    n = 1
    while True:
        candidate = output_dir / f"{base}-{n}{rest}"
        if not candidate.exists():
            return candidate
        n += 1


def _atomic_write_bytes(final_path: Path, data: bytes) -> None:
    final_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_path_str = tempfile.mkstemp(
        prefix=".tmp_" + final_path.stem,
        suffix=final_path.suffix,
        dir=str(final_path.parent),
    )
    tmp_path = Path(tmp_path_str)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp_path, final_path)
    except Exception:
        tmp_path.unlink(missing_ok=True)
        raise


def write_csv_no_bom(out_rows: list[dict[str, str]], columns: list[str]) -> bytes:
    import io

    buf = io.StringIO(newline="")
    writer = csv.DictWriter(buf, fieldnames=columns, lineterminator="\r\n")
    writer.writeheader()
    for row in out_rows:
        writer.writerow(row)
    return buf.getvalue().encode("utf-8")  # utf-8 WITHOUT BOM (not utf-8-sig)


def write_rejects_csv(rejects: list[RejectRecord]) -> bytes:
    import io

    buf = io.StringIO(newline="")
    writer = csv.writer(buf, lineterminator="\r\n")
    writer.writerow(["row_number", "column", "reason_code"])
    for r in rejects:
        writer.writerow([r.row_number, r.column, r.reason_code])
    return buf.getvalue().encode("utf-8")


@dataclass
class WrittenFiles:
    processed_csv: Path
    manifest_json: Path
    rejects_csv: Path | None


def write_outputs_atomic(
    output_dir: Path,
    stem: str,
    csv_bytes: bytes,
    manifest: dict,
    rejects: list[RejectRecord],
) -> WrittenFiles:
    """Writes processed CSV + manifest (+ rejects, if any) atomically.
    Caller MUST have already run the full policy check; this function does
    not re-check policy, it only persists already-approved output.
    """
    processed_path = unique_path(output_dir, f"{stem}.processed.csv")
    _atomic_write_bytes(processed_path, csv_bytes)

    manifest_bytes = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    manifest_path = unique_path(output_dir, f"{stem}.manifest.json")
    _atomic_write_bytes(manifest_path, manifest_bytes)

    rejects_path = None
    if rejects:
        rejects_path = unique_path(output_dir, f"{stem}.rejects.csv")
        _atomic_write_bytes(rejects_path, write_rejects_csv(rejects))

    return WrittenFiles(processed_csv=processed_path, manifest_json=manifest_path, rejects_csv=rejects_path)


def cleanup_path(path: Path) -> None:
    """Best-effort delete of a temp/partial file. Never raises."""
    try:
        path.unlink(missing_ok=True)
    except OSError:
        pass
