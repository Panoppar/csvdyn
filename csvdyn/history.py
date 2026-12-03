"""Local conversion history (JSON file). Used only to warn the user when
they are about to reprocess a file they've already converted. Stores no
cell values, no filenames unless log_filenames is explicitly enabled --
only sha256 of the source file, status, and timestamp.
"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass, field
from pathlib import Path


@dataclass
class HistoryEntry:
    source_sha256: str
    status: str  # "success" | "failed"
    timestamp: str
    source_filename: str | None = None  # only set if log_filenames is enabled


@dataclass
class ConversionHistory:
    path: Path
    entries: list[HistoryEntry] = field(default_factory=list)

    @staticmethod
    def load(path: Path) -> "ConversionHistory":
        if not path.exists():
            return ConversionHistory(path=path, entries=[])
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (json.JSONDecodeError, OSError):
            return ConversionHistory(path=path, entries=[])
        entries = [HistoryEntry(**e) for e in data.get("entries", [])]
        return ConversionHistory(path=path, entries=entries)

    def was_previously_processed(self, source_sha256: str) -> HistoryEntry | None:
        for e in reversed(self.entries):
            if e.source_sha256 == source_sha256 and e.status == "success":
                return e
        return None

    def record(
        self,
        source_sha256: str,
        status: str,
        source_filename: str | None = None,
        log_filenames: bool = False,
    ) -> None:
        self.entries.append(
            HistoryEntry(
                source_sha256=source_sha256,
                status=status,
                timestamp=time.strftime("%Y-%m-%dT%H:%M:%S"),
                source_filename=source_filename if log_filenames else None,
            )
        )
        self._trim()
        self._save()

    def _trim(self, max_entries: int = 5000) -> None:
        if len(self.entries) > max_entries:
            self.entries = self.entries[-max_entries:]

    def _save(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"entries": [vars(e) for e in self.entries]}
        self.path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def default_history_path() -> Path:
    import os

    base = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
    return base / "csvdyn" / "history.json"
