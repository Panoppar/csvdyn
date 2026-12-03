"""Spec section 6, security tests: no output file may ever contain
plaintext of a must_hash column, using sample data with known values.
"""

import json
from pathlib import Path

from csvdyn.config import load_ruleset
from csvdyn.controller import process_file

SAMPLE = Path(__file__).resolve().parent.parent / "sample_data" / "appointmentlist.csv"

KNOWN_PLAINTEXT_VALUES = [
    "HN00001",
    "HN00002",
    "HN00003",
    "0811111111",
    "0822222222",
    "0833333333",
    "0844444444",
    "0855555555",
    "สมชาย ใจดี",
    "วรรณา สุขใส",
    "ประเสริฐ มั่งมี",
    "สมหญิง ใจดี",
    "วิชัย สุขใส",
]


def test_output_csv_never_contains_known_plaintext_values(tmp_path: Path):
    rs = load_ruleset()
    outcome = process_file(SAMPLE, rs, output_dir=tmp_path)
    assert outcome.success

    csv_text = outcome.released.processed_csv_path.read_text(encoding="utf-8")
    for value in KNOWN_PLAINTEXT_VALUES:
        assert value not in csv_text, f"plaintext leak of {value!r} in output CSV"


def test_manifest_never_contains_cell_values(tmp_path: Path):
    rs = load_ruleset()
    outcome = process_file(SAMPLE, rs, output_dir=tmp_path)
    assert outcome.success

    manifest_text = outcome.released.manifest_json_path.read_text(encoding="utf-8")
    for value in KNOWN_PLAINTEXT_VALUES:
        assert value not in manifest_text, f"cell value {value!r} leaked into manifest"

    # Sanity: manifest only has the documented metadata keys.
    manifest = json.loads(manifest_text)
    allowed_keys = {
        "source_filename",
        "source_sha256",
        "output_sha256",
        "rule",
        "config_version",
        "hash_scheme_version",
        "argon2",
        "salt_label",
        "rows_in",
        "rows_out",
        "rows_rejected",
        "timestamp",
        "program_version",
    }
    assert set(manifest.keys()) <= allowed_keys
