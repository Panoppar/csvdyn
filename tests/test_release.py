from pathlib import Path

from csvdyn.output_writer import sha256_file, write_csv_no_bom, write_outputs_atomic
from csvdyn.release import release_output


def test_release_output_returns_validated_object_with_disk_sha256(tmp_path: Path):
    csv_bytes = write_csv_no_bom([{"a": "1"}], ["a"])
    written = write_outputs_atomic(tmp_path, "stem", csv_bytes, {"x": 1}, [])

    released = release_output(written, rule_name="r", rows_in=1, rows_out=1, rows_rejected=0)

    assert released.processed_csv_sha256 == sha256_file(written.processed_csv)
    assert released.rule_name == "r"
    assert released.rows_in == 1
    assert released.processed_csv_path == written.processed_csv
