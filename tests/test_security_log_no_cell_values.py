"""Spec section 6: grep the log file for known sample cell values after a
real run and confirm none of them leaked in."""

from pathlib import Path

from csvdyn.config import load_ruleset
from csvdyn.controller import process_file
from csvdyn.logging_setup import configure_logging

SAMPLE = Path(__file__).resolve().parent.parent / "sample_data" / "appointmentlist.csv"

KNOWN_PLAINTEXT_VALUES = ["HN00001", "0811111111", "สมชาย ใจดี", "สมหญิง ใจดี"]


def test_log_file_never_contains_cell_values(tmp_path: Path):
    log_path = tmp_path / "csvdyn.log"
    configure_logging(log_path)

    rs = load_ruleset()
    outcome = process_file(SAMPLE, rs, output_dir=tmp_path / "out", log_filenames=False)
    assert outcome.success

    log_text = log_path.read_text(encoding="utf-8")
    assert log_text.strip() != ""
    for value in KNOWN_PLAINTEXT_VALUES:
        assert value not in log_text

    # filename must also be absent when log_filenames is off (default)
    assert "appointmentlist.csv" not in log_text
