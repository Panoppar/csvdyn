from pathlib import Path

from csvdyn.history import ConversionHistory


def test_history_warns_on_reprocessed_file(tmp_path: Path):
    history_path = tmp_path / "history.json"
    history = ConversionHistory.load(history_path)
    assert history.was_previously_processed("abc123") is None

    history.record("abc123", status="success")
    reloaded = ConversionHistory.load(history_path)
    assert reloaded.was_previously_processed("abc123") is not None


def test_history_does_not_warn_for_failed_runs(tmp_path: Path):
    history = ConversionHistory.load(tmp_path / "history.json")
    history.record("abc123", status="failed")
    assert history.was_previously_processed("abc123") is None


def test_history_filename_omitted_unless_log_filenames_enabled(tmp_path: Path):
    history = ConversionHistory.load(tmp_path / "history.json")
    history.record("abc123", status="success", source_filename="patient_name_file.csv", log_filenames=False)
    assert history.entries[-1].source_filename is None

    history.record("def456", status="success", source_filename="patient_name_file.csv", log_filenames=True)
    assert history.entries[-1].source_filename == "patient_name_file.csv"
