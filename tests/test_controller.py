import json
import shutil
from pathlib import Path

from csvdyn.config import load_ruleset
from csvdyn.controller import build_preview, process_file
from csvdyn.policy import ERR_NO_RULE

SAMPLE = Path(__file__).resolve().parent.parent / "sample_data" / "appointmentlist.csv"


def test_build_preview_matches_appointment_list_and_shows_only_hashed_values():
    rs = load_ruleset()
    preview = build_preview(SAMPLE, rs)
    assert preview.matched
    assert preview.rule_name == "appointment_list"
    assert "HN00001" not in str(preview.preview_rows)
    assert "สมชาย" not in str(preview.preview_rows)


def test_process_file_writes_output_and_manifest(tmp_path: Path):
    rs = load_ruleset()
    outcome = process_file(SAMPLE, rs, output_dir=tmp_path)
    assert outcome.success
    assert outcome.rows_in == 3
    assert outcome.rows_out == 3
    assert outcome.released is not None
    assert outcome.released.processed_csv_path.exists()
    assert outcome.released.manifest_json_path.exists()

    manifest = json.loads(outcome.released.manifest_json_path.read_text(encoding="utf-8"))
    assert manifest["rule"] == "appointment_list"
    assert manifest["rows_in"] == 3


def test_process_file_with_unmatched_header_writes_nothing(tmp_path: Path):
    bad_csv = tmp_path / "unknown.csv"
    bad_csv.write_text("a,b,c\n1,2,3\n", encoding="utf-8")

    rs = load_ruleset()
    out_dir = tmp_path / "out"
    outcome = process_file(bad_csv, rs, output_dir=out_dir)

    assert not outcome.success
    assert outcome.error_code == ERR_NO_RULE
    assert not out_dir.exists() or list(out_dir.iterdir()) == []


def test_process_file_rejects_file_with_too_many_bad_rows(tmp_path: Path):
    header = "no.,date,time,hn,gender,age,name,phone,nok phone,nok name,status,comment\n"
    rows = "".join(f"{i},BAD-DATE,09:00,HN{i},M,1,n,1,2,3,ok,c\n" for i in range(10))
    broken_csv = tmp_path / "broken.csv"
    broken_csv.write_text(header + rows, encoding="utf-8")

    rs = load_ruleset()
    out_dir = tmp_path / "out"
    outcome = process_file(broken_csv, rs, output_dir=out_dir)

    assert not outcome.success
    assert not out_dir.exists() or list(out_dir.iterdir()) == []
