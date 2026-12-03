from pathlib import Path

from csvdyn.settings import load_output_dir


def test_missing_settings_file_uses_fallback(tmp_path: Path):
    fallback = tmp_path / "fallback_output"
    result = load_output_dir(settings_path=tmp_path / "does_not_exist.json", fallback=fallback)
    assert result == fallback


def test_settings_file_overrides_output_dir(tmp_path: Path):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text('{"output_dir": "D:\\\\csvdyn_custom_output"}', encoding="utf-8")
    result = load_output_dir(settings_path=settings_path, fallback=tmp_path / "unused")
    assert str(result) == "D:\\csvdyn_custom_output"


def test_malformed_settings_file_falls_back(tmp_path: Path):
    settings_path = tmp_path / "settings.json"
    settings_path.write_text("{not valid json", encoding="utf-8")
    fallback = tmp_path / "fallback_output"
    result = load_output_dir(settings_path=settings_path, fallback=fallback)
    assert result == fallback
