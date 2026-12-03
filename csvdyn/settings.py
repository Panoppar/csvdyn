"""IT-managed settings.json, read-only to the end user (no in-app screen
edits it). Currently the only supported key is `output_dir`, used to
override the default `%USERPROFILE%\\Documents\\csvdyn_output` (spec
3.2). Missing file or missing key = use the default; this file is
optional.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path


def _app_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def default_settings_path() -> Path:
    return _app_root() / "settings.json"


def load_output_dir(settings_path: Path | None = None, fallback: Path | None = None) -> Path:
    settings_path = settings_path or default_settings_path()
    fallback = fallback or (Path.home() / "Documents" / "csvdyn_output")

    if not settings_path.exists():
        return fallback

    try:
        data = json.loads(settings_path.read_text(encoding="utf-8"))
    except (json.JSONDecodeError, OSError):
        return fallback

    raw = data.get("output_dir")
    if not raw:
        return fallback

    return Path(raw).expanduser()
