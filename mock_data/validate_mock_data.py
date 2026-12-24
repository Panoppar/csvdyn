"""Sanity-checks the files generate_mock_data.py produced against
csvdyn's real rules: every file must match exactly the rule it was
generated for, and a sample of its rows must pass the full transform +
policy gate (not the whole file -- Argon2id hashing thousands of rows is
intentionally slow, by design, so we only sample for a quick check here;
run csvdyn itself for full-file validation).
"""

from __future__ import annotations

import csv
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from csvdyn.config import load_ruleset  # noqa: E402
from csvdyn.policy import run_all_checks  # noqa: E402
from csvdyn.transform import apply_rule  # noqa: E402

RULESET = load_ruleset()
MOCK_DIR = Path(__file__).resolve().parent

EXPECTED_FILE_TO_RULE = {
    "outpatientstatistics.csv": "outpatientstatistics",
    "patientwaitingtimestatisticsop.csv": "patient_waiting_time_statistics_op",
    "referoutstatistic.csv": "referoutstatistic",
    "Revisit48Hr.csv": "revisit_48hr",
    "Revisit72Hr.csv": "revisit_72hr",
    "appointmentlist.csv": "appointment_list",
    "appointmentlist_noshow.csv": "appointment_list_noshow",
    "appointmentisnotarrive.csv": "appointment_not_arrive",
    "patientonwards.csv": "patient_on_wards",
    "dischargedpatientlist.csv": "discharged_patient_list",
    "readmit24hr.csv": "readmit_24hr",
    "readmit28day.csv": "readmit_28day",
    "topdiagnosisreport.csv": "topdiagnosisreport",
    "top10diagnosisrforipd.csv": "top10_diagnosis_ipd",
    "drugdispense_by_benefits.csv": "drugdispense_by_benefits",
    **{f"revenuebypayoropd_2026-{m:02d}.csv": "revenuebypayoropd" for m in range(1, 13)},
    **{f"revenuebypayoripd_2026-{m:02d}.csv": "revenuebypayoripd" for m in range(1, 13)},
}

SAMPLE_SIZE = 200
failures = []

for filename, expected_rule in EXPECTED_FILE_TO_RULE.items():
    path = MOCK_DIR / filename
    if not path.exists():
        failures.append(f"{filename}: file does not exist")
        continue

    with open(path, "rb") as f:
        text = f.read().decode("utf-8-sig")
    import io
    reader = csv.DictReader(io.StringIO(text))
    header = reader.fieldnames or []
    all_rows = list(reader)

    rule = RULESET.match(header, filename=filename)
    if rule is None:
        failures.append(f"{filename}: header did not match ANY rule")
        continue
    if rule.name != expected_rule:
        failures.append(f"{filename}: matched '{rule.name}', expected '{expected_rule}'")
        continue

    sample = all_rows[:SAMPLE_SIZE]
    result = apply_rule(sample, rule, RULESET.policy)
    reject_ratio = result.rows_rejected / max(1, result.rows_in)
    if reject_ratio > 0.05:
        reasons = {r.reason_code for r in result.rejects}
        failures.append(f"{filename}: {result.rows_rejected}/{result.rows_in} sampled rows rejected ({reasons})")
        continue

    outcome = run_all_checks(rule, RULESET.policy, result, hash_len=RULESET.argon2.hash_len)
    if not outcome.ok:
        failures.append(f"{filename}: policy gate failed on sample -- {outcome.error_code}")
        continue

    print(f"OK  {filename:38s} rule={rule.name:35s} total_rows={len(all_rows):6d} sample_rejects={result.rows_rejected}/{len(sample)}")

print()
if failures:
    print("FAILURES:")
    for f in failures:
        print(" -", f)
    sys.exit(1)
else:
    print(f"All {len(EXPECTED_FILE_TO_RULE)} mock files validated against their rules (sampled {SAMPLE_SIZE} rows each).")
