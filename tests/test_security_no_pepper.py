"""Spec section 6: no CSV_PEPPER, pepper_env, or keyring/Credential
Manager code may exist anywhere in csvdyn/ or config/. This greps the
actual source tree rather than trusting any one module.
"""

import re

from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
# Actual code usage, not mere documentation mentions -- the spec allows
# docstrings/comments to say "there is no pepper", but no identifier,
# import, or env-var read may exist.
FORBIDDEN_CODE_PATTERNS = [
    re.compile(r"\bCSV_PEPPER\b"),
    re.compile(r"\bpepper_env\b"),
    re.compile(r"\bREQUIRED_ENV\b"),
    re.compile(r"^\s*import\s+keyring", re.MULTILINE),
    re.compile(r"\bkeyring\.\w+\("),
    re.compile(r"\bwin32cred\b"),
]
SCAN_DIRS = ["csvdyn", "config"]

_TRIPLE_QUOTED = re.compile(r'("""|\'\'\')(.*?)(\1)', re.DOTALL)
_LINE_COMMENT = re.compile(r"#.*")


def _strip_docs_and_comments(source: str) -> str:
    without_docstrings = _TRIPLE_QUOTED.sub("", source)
    return _LINE_COMMENT.sub("", without_docstrings)


def test_no_pepper_or_secret_code_in_source_tree():
    offenders = []
    for dirname in SCAN_DIRS:
        base = ROOT / dirname
        if not base.exists():
            continue
        for path in base.rglob("*"):
            if not path.is_file():
                continue
            if path.suffix not in (".py", ".yaml", ".yml", ".json"):
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            code_only = _strip_docs_and_comments(text) if path.suffix == ".py" else text
            for pattern in FORBIDDEN_CODE_PATTERNS:
                if pattern.search(code_only):
                    offenders.append(f"{path.relative_to(ROOT)}: {pattern.pattern}")
    assert offenders == [], f"forbidden pepper/secret code found: {offenders}"


def test_requirements_lock_has_no_keyring_dependency():
    lock_text = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    assert "keyring" not in lock_text.lower()
