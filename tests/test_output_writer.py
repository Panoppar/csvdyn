import json
from pathlib import Path

from csvdyn.output_writer import (
    build_output_stem,
    sha256_bytes,
    unique_path,
    write_csv_no_bom,
    write_outputs_atomic,
)
from csvdyn.transform import RejectRecord


def test_write_csv_no_bom(tmp_path: Path):
    data = write_csv_no_bom([{"a": "1", "b": "2"}], ["a", "b"])
    assert not data.startswith(b"\xef\xbb\xbf")
    assert data.decode("utf-8").startswith("a,b\r\n")


def test_unique_path_never_collides(tmp_path: Path):
    (tmp_path / "x.csv").write_text("existing")
    p1 = unique_path(tmp_path, "x.csv")
    assert p1.name == "x-1.csv"
    p1.write_text("first")
    p2 = unique_path(tmp_path, "x.csv")
    assert p2.name == "x-2.csv"


def test_build_output_stem_contains_short_hash_and_stem():
    stem = build_output_stem(Path("appointmentlist.csv"), "a" * 64)
    assert stem.endswith("_appointmentlist")
    assert "a" * 12 in stem


def test_atomic_write_leaves_no_partial_files_on_disk(tmp_path: Path):
    csv_bytes = write_csv_no_bom([{"a": "1"}], ["a"])
    manifest = {"rows_in": 1}
    written = write_outputs_atomic(tmp_path, "stem", csv_bytes, manifest, [])

    assert written.processed_csv.exists()
    assert written.manifest_json.exists()
    assert written.rejects_csv is None

    leftover_tmp = [p for p in tmp_path.iterdir() if p.name.startswith(".tmp_")]
    assert leftover_tmp == []

    loaded_manifest = json.loads(written.manifest_json.read_text(encoding="utf-8"))
    assert loaded_manifest["rows_in"] == 1


def test_rejects_csv_written_only_when_there_are_rejects(tmp_path: Path):
    csv_bytes = write_csv_no_bom([{"a": "1"}], ["a"])
    rejects = [RejectRecord(row_number=1, column="date", reason_code="E-ROW-DATE")]
    written = write_outputs_atomic(tmp_path, "stem", csv_bytes, {}, rejects)
    assert written.rejects_csv is not None
    content = written.rejects_csv.read_text(encoding="utf-8")
    assert "E-ROW-DATE" in content
    assert "date" in content


def test_sha256_bytes_is_stable():
    assert sha256_bytes(b"x") == sha256_bytes(b"x")
    assert sha256_bytes(b"x") != sha256_bytes(b"y")
