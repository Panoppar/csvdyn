"""Exercises every rule added for the hospital report file types beyond
appointmentlist.csv: each one must match its declared header, hash the
right columns in the right mode (deterministic Argon2id for HN/Patient
ID, plain SHA-256 for VN/AN-shaped columns), drop the right columns, and
pass the full policy gate end to end.
"""

import re

import pytest

from csvdyn.config import load_ruleset
from csvdyn.hashing import is_valid_hex_string_or_empty
from csvdyn.policy import run_all_checks
from csvdyn.transform import apply_rule

RULESET = load_ruleset()

ARGON2_HEX_LEN = RULESET.argon2.hash_len * 2
SHA256_HEX_LEN = 64


def _is_argon2_hash(v):
    return is_valid_hex_string_or_empty(v, ARGON2_HEX_LEN) and v != ""


def _is_sha256_hash(v):
    return is_valid_hex_string_or_empty(v, SHA256_HEX_LEN) and v != ""


# Each case: (rule_name, header, sample_row, argon2_hashed_targets,
#             sha256_hashed_targets, dropped_targets, kept_targets_sample)
CASES = [
    (
        "drugdispense_by_benefits",
        ["ชื่อยา", "รหัสยา", "จำนวน", "หน่วย", "มูลค่า", "ต้นทุน", "service point", "payor plan", "agreement plan"],
        {
            "ชื่อยา": "Paracetamol",
            "รหัสยา": "D001",
            "จำนวน": "10",
            "หน่วย": "เม็ด",
            "มูลค่า": "100",
            "ต้นทุน": "50",
            "service point": "OPD",
            "payor plan": "UC",
            "agreement plan": "std",
        },
        [],
        [],
        [],
        {"drug_name": "Paracetamol", "drug_code": "D001"},
    ),
    (
        "outpatientstatistics",
        ["No.", "Date", "HN", "VN", "Patient Name", "Age", "Doctor", "Diagnosis", "ICD 10", "Payor", "D/C Date"],
        {
            "No.": "1",
            "Date": "2026-01-05",
            "HN": "HN00001",
            "VN": "VN00001",
            "Patient Name": "สมชาย ใจดี",
            "Age": "45",
            "Doctor": "นพ.สมหมาย",
            "Diagnosis": "J00",
            "ICD 10": "J00",
            "Payor": "UC",
            "D/C Date": "2026-01-05",
        },
        ["hn"],
        ["vn"],
        ["patient_name", "doctor", "diagnosis"],
        {"icd10": "J00", "payor": "UC"},
    ),
    (
        "referoutstatistic",
        ["No.", "Visit Date", "HN", "VN/AN", "Refer To", "Refer From", "Refer to Doctor", "Refer Date", "Refer Category", "Cause"],
        {
            "No.": "1",
            "Visit Date": "2026-01-05",
            "HN": "HN00001",
            "VN/AN": "VN00001",
            "Refer To": "Hospital B",
            "Refer From": "Hospital A",
            "Refer to Doctor": "นพ.สมหมาย",
            "Refer Date": "2026-01-06",
            "Refer Category": "urgent",
            "Cause": "specialist needed",
        },
        ["hn"],
        ["vn_an"],
        ["refer_to_doctor"],
        {"refer_to": "Hospital B", "cause": "specialist needed"},
    ),
    (
        "topdiagnosisreport",
        ["No.", "Code", "Problem", "Total"],
        {"No.": "1", "Code": "J00", "Problem": "Common cold", "Total": "42"},
        [],
        [],
        [],
        {"code": "J00", "problem": "Common cold", "total": "42"},
    ),
    (
        "top10_diagnosis_ipd",
        ["No", "Code", "Problem", "Total"],
        {"No": "1", "Code": "J00", "Problem": "Common cold", "Total": "42"},
        [],
        [],
        [],
        {"code": "J00"},
    ),
    (
        "revisit_48hr",
        ["No.", "LastVisitDate", "LastDichargeDate", "HN", "VN", "PatientName", "Age", "CurrentDiag", "LastDiag"],
        {
            "No.": "1",
            "LastVisitDate": "2026-01-01",
            "LastDichargeDate": "2026-01-02",
            "HN": "HN00001",
            "VN": "VN00001",
            "PatientName": "สมชาย",
            "Age": "45",
            "CurrentDiag": "J00",
            "LastDiag": "J01",
        },
        ["hn"],
        ["vn"],
        ["patient_name"],
        {"current_diag": "J00", "last_diag": "J01"},
    ),
    (
        "revisit_72hr",
        ["No", "Revisit VN", "Revisit Date", "LastVisitDate", "LastDichargeDate", "HN", "PatientName", "Revisit Department", "Age", "PatientContact", "Ward", "Bed"],
        {
            "No": "1",
            "Revisit VN": "VN00099",
            "Revisit Date": "2026-01-03",
            "LastVisitDate": "2026-01-01",
            "LastDichargeDate": "2026-01-02",
            "HN": "HN00001",
            "PatientName": "สมชาย",
            "Revisit Department": "ER",
            "Age": "45",
            "PatientContact": "0811111111",
            "Ward": "W1",
            "Bed": "B1",
        },
        ["hn"],
        ["revisit_vn"],
        ["patient_name", "patient_contact"],
        {"ward": "W1", "bed": "B1"},
    ),
    (
        "appointment_not_arrive",
        ["No.", "AppointmentDate", "HN", "PatientName", "MobilePhone", "Careprovider", "Status", "Comment"],
        {
            "No.": "1",
            "AppointmentDate": "2026-01-05",
            "HN": "HN00001",
            "PatientName": "สมชาย",
            "MobilePhone": "0811111111",
            "Careprovider": "นพ.สมหมาย",
            "Status": "no-show",
            "Comment": "called, no answer",
        },
        ["hn"],
        [],
        ["patient_name", "mobile_phone", "careprovider", "comment"],
        {"status": "no-show"},
    ),
    (
        "appointment_list_noshow",
        ["No", "Date", "Time", "HN", "Gender", "Age", "Name", "Phone", "Nok Phone", "Nok Name", "status", "Comments"],
        {
            "No": "1",
            "Date": "2026-01-05",
            "Time": "09:00",
            "HN": "HN00001",
            "Gender": "M",
            "Age": "45",
            "Name": "สมชาย",
            "Phone": "0811111111",
            "Nok Phone": "0822222222",
            "Nok Name": "สมหญิง",
            "status": "no-show",
            "Comments": "x",
        },
        ["hn"],
        [],
        ["name", "phone", "nok_phone", "nok_name", "comments"],
        {"gender": "M", "status": "no-show"},
    ),
    (
        "patient_on_wards",
        ["No", "Date", "HN", "AN", "Patient Name", "Age", "Doctor", "Diagnosis", "ICD10", "Payor", "Nationality", "Bed", "LOS", "Total", "Deposit", "Balance"],
        {
            "No": "1",
            "Date": "2026-01-05",
            "HN": "HN00001",
            "AN": "AN00001",
            "Patient Name": "สมชาย",
            "Age": "45",
            "Doctor": "นพ.สมหมาย",
            "Diagnosis": "J00",
            "ICD10": "J00",
            "Payor": "UC",
            "Nationality": "Thai",
            "Bed": "B1",
            "LOS": "3",
            "Total": "1000",
            "Deposit": "500",
            "Balance": "500",
        },
        ["hn"],
        ["an"],
        ["patient_name", "doctor", "diagnosis"],
        {"bed": "B1", "los": "3"},
    ),
    (
        "readmit_28day",
        ["No.", "LastVisitDate", "LastDichargeDate", "CurrentVisitDate", "HN", "AN", "PatientName", "Age", "Mobile Phone", "Diagnosis"],
        {
            "No.": "1",
            "LastVisitDate": "2026-01-01",
            "LastDichargeDate": "2026-01-02",
            "CurrentVisitDate": "2026-01-20",
            "HN": "HN00001",
            "AN": "AN00001",
            "PatientName": "สมชาย",
            "Age": "45",
            "Mobile Phone": "0811111111",
            "Diagnosis": "J00",
        },
        ["hn"],
        ["an"],
        ["patient_name", "mobile_phone"],
        {"diagnosis": "J00"},
    ),
    (
        "readmit_24hr",
        ["No.", "LastVisitDate", "LastDichargeDate", "HN", "VN", "PatientName", "Age", "PatientContact", "Ward", "Bed"],
        {
            "No.": "1",
            "LastVisitDate": "2026-01-01",
            "LastDichargeDate": "2026-01-02",
            "HN": "HN00001",
            "VN": "VN00001",
            "PatientName": "สมชาย",
            "Age": "45",
            "PatientContact": "0811111111",
            "Ward": "W1",
            "Bed": "B1",
        },
        ["hn"],
        ["vn"],
        ["patient_name", "patient_contact"],
        {"ward": "W1"},
    ),
    (
        "discharged_patient_list",
        ["No.", "Admitted Date", "Bed", "HN", "AN", "Patient Name", "Age/Sex", "Patient Contact", "Careprovider", "Medical D/C", "Discharged Date", "LOS", "Diagnosis"],
        {
            "No.": "1",
            "Admitted Date": "2026-01-01",
            "Bed": "B1",
            "HN": "HN00001",
            "AN": "AN00001",
            "Patient Name": "สมชาย",
            "Age/Sex": "45/M",
            "Patient Contact": "0811111111",
            "Careprovider": "นพ.สมหมาย",
            "Medical D/C": "recovered",
            "Discharged Date": "2026-01-05",
            "LOS": "4",
            "Diagnosis": "J00",
        },
        ["hn"],
        ["an"],  # AN hashed per the blanket VN/AN rule even though this
        # file's own notes didn't call it out individually
        ["patient_name", "patient_contact", "careprovider", "age_sex"],
        {"los": "4", "diagnosis": "J00", "age": "40-49", "sex": "M"},
    ),
    (
        "patient_waiting_time_statistics_op",
        [
            "No", "Visit Date", "Patient ID", "Patient Name", "Regis.", "Arrived", "Sent To Doctor",
            "Consult Start", "Consult End", "Medical Discharge", "Financial Discharge",
            "Medicine Dispense", "Wait For Doctor", "Wait For Billing (mins)", "Wait For Pharmacy",
        ],
        {
            "No": "1",
            "Visit Date": "2026-01-05",
            "Patient ID": "HN00001",
            "Patient Name": "สมชาย",
            "Regis.": "08:00",
            "Arrived": "08:05",
            "Sent To Doctor": "08:10",
            "Consult Start": "08:15",
            "Consult End": "08:30",
            "Medical Discharge": "08:35",
            "Financial Discharge": "08:40",
            "Medicine Dispense": "08:50",
            "Wait For Doctor": "5",
            "Wait For Billing (mins)": "5",
            "Wait For Pharmacy": "10",
        },
        ["hn"],  # "Patient ID" hashes into the SAME target name "hn"
        [],
        ["patient_name"],
        {"wait_for_doctor": "5"},
    ),
]


@pytest.mark.parametrize(
    "rule_name,header,row,argon2_targets,sha256_targets,dropped_targets,kept_sample",
    CASES,
    ids=[c[0] for c in CASES],
)
def test_rule_matches_hashes_drops_and_keeps_correctly(
    rule_name, header, row, argon2_targets, sha256_targets, dropped_targets, kept_sample
):
    rule = RULESET.match(header)
    assert rule is not None, f"no rule matched header for {rule_name}"
    assert rule.name == rule_name

    result = apply_rule([row], rule, RULESET.policy)
    assert result.rows_rejected == 0, f"unexpected rejects: {result.rejects}"
    out = result.out_rows[0]

    for target in argon2_targets:
        assert target in out
        assert _is_argon2_hash(out[target]), f"{target} is not a valid Argon2id-length hex hash: {out[target]!r}"

    for target in sha256_targets:
        assert target in out
        assert _is_sha256_hash(out[target]), f"{target} is not a valid 64-hex-char SHA-256 digest: {out[target]!r}"

    for target in dropped_targets:
        assert target not in out, f"{target} should have been dropped but is in output"

    for target, expected_value in kept_sample.items():
        assert out.get(target) == expected_value, f"{target} should be kept as-is"

    # Full policy gate must pass for every one of these rules.
    outcome = run_all_checks(rule, RULESET.policy, result, hash_len=RULESET.argon2.hash_len)
    assert outcome.ok, f"policy gate failed for {rule_name}: {outcome.error_code}"


def test_every_rule_name_is_unique():
    names = [r.name for r in RULESET.rules]
    assert len(names) == len(set(names))


def test_rules_with_the_same_header_are_told_apart_by_filename():
    """Two rules may share a header (the OPD and IPD revenue exports do) only
    if every rule in that group has its own filename_hint and no hint is
    contained in another, so RuleSet.match can always pick exactly one."""
    groups = {}
    for rule in RULESET.rules:
        groups.setdefault(rule.normalized_header_set(), []).append(rule)
    for rules in groups.values():
        if len(rules) == 1:
            continue
        names = [r.name for r in rules]
        hints = [(r.filename_hint or "").lower() for r in rules]
        assert all(hints), f"{names} share a header, so each needs a filename_hint"
        for i, a in enumerate(hints):
            for j, b in enumerate(hints):
                assert i == j or a not in b, f"filename_hint {a!r} is inside {b!r} ({names})"


def test_revenue_exports_route_by_filename():
    opd = next(r for r in RULESET.rules if r.name == "revenuebypayoropd")
    header = [c.source for c in opd.columns]
    assert RULESET.match(header, "revenuebypayoropd_2026-03.csv").name == "revenuebypayoropd"
    assert RULESET.match(header, "RevenueByPayorIPD_2026-03.csv").name == "revenuebypayoripd"


def test_shared_header_without_a_telling_filename_is_refused():
    opd = next(r for r in RULESET.rules if r.name == "revenuebypayoropd")
    header = [c.source for c in opd.columns]
    assert RULESET.match(header) is None
    assert RULESET.match(header, "revenue_march.csv") is None


def test_vn_and_an_shaped_columns_are_sha256_everywhere():
    """Blanket rule: every VN/AN-style column, across every rule, must be
    hashed with mode=sha256, never deterministic/Argon2id and never kept
    or dropped."""
    vn_an_source_pattern = re.compile(r"^(vn|an|vn/an|revisit vn)$", re.IGNORECASE)
    for rule in RULESET.rules:
        for col in rule.columns:
            if vn_an_source_pattern.match(col.source.strip()):
                assert col.action == "hash", f"{rule.name}.{col.source} should be hashed, not {col.action}"
                assert col.mode == "sha256", f"{rule.name}.{col.source} should use sha256 mode, not {col.mode}"
