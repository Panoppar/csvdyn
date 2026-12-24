"""Generates realistic, fully synthetic multi-month hospital activity
data across every csvdyn report file type, for downstream data-analytics
and dashboard use. Entirely fictional -- no real patient, staff, or
hospital data. Deliberately separate from sample_data/, which holds the
small fixed fixtures the test suite asserts against; regenerating this
mock data must never touch those.

Date range: 2025-07-01 to 2026-12-31 (Gregorian), periodically extended
(originally 2026-12-05, then 2026-12-10, then 2026-12-22) to keep the
dataset current through "today" as the project went on. This was
originally requested as
01/07/2568 - 05/12/2569 in Thai Buddhist Era years; BE year - 543 = CE
year (2568 -> 2025, 2569 -> 2026). Gregorian was chosen for the actual
date VALUES written into these files because (a) csvdyn's own
appointment_list rule parses dates assuming Gregorian years, and (b) a
downstream analytics/dashboard pipeline almost certainly expects
Gregorian too. csvdyn does not currently convert BE to CE anywhere -- if
the hospital's real HIS exports actually use BE years in their date
columns, that is a real format difference to confirm before using this
as a stand-in for a real export shape.

The generator builds one coherent "virtual hospital" (a fixed patient
population, doctor roster, diagnosis/drug/ward catalogs) and simulates
day-by-day OPD visits and IPD admissions across the whole range, then
derives every report file from those same underlying events -- so a
patient's HN, a visit's VN, an admission's AN, and the age/diagnosis/
doctor attached to them are consistent across every file that
references them, the same way they would be in a real hospital's
reporting suite.

Run: python generate_mock_data.py
Writes 15 CSV files into this directory, overwriting any previous run.
"""

from __future__ import annotations

import csv
import random
from collections import Counter
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

from _env_guard import require_dev_environment

require_dev_environment("generate_mock_data.py")

random.seed(20260701)  # reproducible -- same output every run

OUT_DIR = Path(__file__).resolve().parent

START_DATE = date(2025, 7, 1)
END_DATE = date(2026, 12, 31)

# ---------------------------------------------------------------------------
# Catalogs
# ---------------------------------------------------------------------------

FIRST_M = [
    "สมชาย", "ประเสริฐ", "วิชัย", "สมศักดิ์", "ธนากร", "กิตติ", "อนุชา", "ชัยวัฒน์", "สุรชัย", "พงศ์พัฒน์",
    "ณัฐพล", "ปิยะ", "เอกชัย", "วีระ", "ไพโรจน์", "มานพ", "สมบัติ", "ศักดิ์ชัย", "บุญชัย", "วรวุฒิ",
    "อดิศักดิ์", "จักรพันธ์", "สุเมธ", "ธีรพงษ์", "กฤษดา", "ยุทธนา", "ประพันธ์", "วัชระ", "สมหมาย", "อำนาจ",
]
FIRST_F = [
    "วรรณา", "สมหญิง", "สุดา", "ปราณี", "กาญจนา", "นิภา", "รัตนา", "มาลี", "จิราพร", "ศิริพร",
    "อรุณี", "ลัดดา", "พิมพ์ใจ", "สุภาพร", "วิไล", "อัมพร", "เพ็ญศรี", "ธิดา", "ปัทมา", "นงลักษณ์",
    "กัญญา", "สุนิสา", "วิภาวรรณ", "อรทัย", "ขวัญใจ", "เยาวลักษณ์", "พรทิพย์", "สายสุนีย์", "ดวงใจ", "ชุติมา",
]
LAST = [
    "ใจดี", "สุขใส", "มั่งมี", "แสงทอง", "รุ่งเรือง", "ศรีสุข", "บุญมา", "ทองดี", "เจริญสุข", "พูลสวัสดิ์",
    "วงศ์ษา", "แก้วมณี", "ชัยสิทธิ์", "ดวงดี", "สายทอง", "ธนบดี", "คงเจริญ", "อ่อนนุช", "พิมพ์ทอง", "ศรีวิไล",
    "มีสุข", "แก้วใส", "เพชรรัตน์", "ทิพยาวงศ์", "บุญรอด", "ศรีประไพ", "วัฒนกุล", "เรืองศรี", "สวัสดิ์วงศ์", "ไพศาล",
]

HOSPITAL_NAME = "โรงพยาบาลตัวอย่าง"  # fictional "Example Hospital" -- never a real facility name

REFER_TO_HOSPITALS = [
    "โรงพยาบาลศูนย์สมมติ", "โรงพยาบาลมหาวิทยาลัยสมมติ", "โรงพยาบาลเฉพาะทางสมมติ",
    "โรงพยาบาลจังหวัดสมมติ", "โรงพยาบาลศูนย์หัวใจสมมติ",
]
REFER_CATEGORY = ["elective", "urgent", "emergency"]
REFER_CATEGORY_W = [0.5, 0.35, 0.15]
REFER_CAUSES = [
    "ต้องการผู้เชี่ยวชาญเฉพาะทาง", "เตียงเต็ม", "อุปกรณ์การแพทย์ไม่พร้อม", "ตามความประสงค์ผู้ป่วย", "ต้องการการผ่าตัดเฉพาะทาง",
]

DEPARTMENTS = ["อายุรกรรม", "ศัลยกรรม", "กุมารเวชกรรม", "สูตินรีเวชกรรม", "ออร์โธปิดิกส์", "โสต ศอ นาสิก", "จักษุ", "ฉุกเฉิน", "ผิวหนัง"]
SERVICE_POINT_FOR_DEPT = {
    "อายุรกรรม": "OPD-MED", "ศัลยกรรม": "OPD-SURG", "กุมารเวชกรรม": "OPD-PED",
    "สูตินรีเวชกรรม": "OPD-OBGYN", "ออร์โธปิดิกส์": "OPD-ORTHO", "โสต ศอ นาสิก": "OPD-ENT",
    "จักษุ": "OPD-EYE", "ฉุกเฉิน": "ER", "ผิวหนัง": "OPD-DERM",
}

WARDS = ["Medical Ward A", "Medical Ward B", "Surgical Ward", "Pediatric Ward", "ICU", "OB-GYN Ward", "Private Ward 1", "Private Ward 2"]

PAYORS = [
    "ประชาชน (สปสช.)",
    "ชำระเงินเอง",
    "สิทธิข้าราชการ",
    "ประกันเอกชน (ประกันอุบัติเหตุ,ประกันกลุ่ม)",
    "สิทธิข้าราชการ กทม.",
    "นักศึกษา (สปสช.)",
    "บุคลากร (สปสช.)",
    "นักศึกษา (สวัสดิการ สจล.)",
    "บุคลากร (สวัสดิการ สจล.)",
    "พ.ร.บ. คุ้มครองผู้ประสบภัยจากรถ",
    "PP (บริการสร้างเสริมสุขภาพและป้องกันโรค)",
    "บุคคลผู้พิการ",
    "สิทธิสังคมสงเคราะห์",
    "VIP/ผู้มีอุปการะคุณ",
    "ต้นสังกัด",
    "ค่าใช้จ่ายของแผนก",
]
PAYOR_W = [0.25, 0.15, 0.10, 0.08, 0.05, 0.05, 0.05, 0.04, 0.04, 0.04, 0.03, 0.03, 0.03, 0.02, 0.02, 0.02]
AGREEMENT_PLANS = ["UC-Standard", "SSS-Standard", "CSMBS-Standard", "Cash", "Private-A", "Private-B"]
AGREEMENT_PLAN_W = [0.45, 0.20, 0.15, 0.08, 0.07, 0.05]

NATIONALITIES = ["Thai"] * 92 + ["Myanmar"] * 4 + ["Lao"] * 2 + ["Cambodian"] * 1 + ["Other"] * 1

# (code, description, weight) -- OPD-shaped diagnoses
OPD_ICD10 = [
    ("J00", "Acute nasopharyngitis [common cold]", 14),
    ("J02.9", "Acute pharyngitis, unspecified", 9),
    ("J06.9", "Acute upper respiratory infection, unspecified", 10),
    ("J18.9", "Pneumonia, unspecified organism", 3),
    ("J45.9", "Asthma, unspecified", 4),
    ("I10", "Essential (primary) hypertension", 12),
    ("E11.9", "Type 2 diabetes mellitus without complications", 10),
    ("E78.5", "Hyperlipidaemia, unspecified", 6),
    ("K29.70", "Gastritis, unspecified, without bleeding", 7),
    ("K59.00", "Constipation, unspecified", 3),
    ("A09", "Infectious gastroenteritis and colitis, unspecified", 6),
    ("N39.0", "Urinary tract infection, site not specified", 5),
    ("M54.5", "Low back pain", 6),
    ("M25.50", "Pain in unspecified joint", 4),
    ("R51", "Headache", 5),
    ("R50.9", "Fever, unspecified", 5),
    ("H10.9", "Unspecified conjunctivitis", 3),
    ("L30.9", "Dermatitis, unspecified", 4),
    ("S01.00", "Open wound of scalp", 1),
    ("S60.9", "Unspecified injury of wrist and hand", 2),
    ("O80", "Encounter for full-term uncomplicated delivery", 1),
    ("Z00.00", "Encounter for general adult medical exam w/o abnormal findings", 3),
    ("F32.9", "Major depressive disorder, single episode, unspecified", 1),
    ("G43.9", "Migraine, unspecified", 2),
    # One representative ICD-10 code per dangerous communicable disease
    # (Communicable Disease Act B.E. 2558, see data_platform/pipeline/sql/
    # gold/17_dangerous_disease_13_map.sql) that actually has a code
    # assigned in Thailand's coding system -- 3 of the 13 (Nipah, Hendra,
    # XDR-TB) genuinely have none, so they're correctly left out here too
    # and will always read 0 on the dashboard's 13-disease trend tab.
    # Weight 0.1 (vs. common cold's 14) keeps these rare -- expected
    # ~10 cases/disease/year over this generator's visit volume -- while
    # surviving a regen/re-upload, unlike a hand-patched demo row.
    ("A20.1", "Plague", 0.1),
    ("B03", "Smallpox", 0.1),
    ("A98.0", "Crimean-Congo haemorrhagic fever", 0.1),
    ("A92.3", "West Nile fever", 0.1),
    ("A95.0", "Yellow fever", 0.1),
    ("A96.2", "Lassa fever", 0.1),
    ("A98.3", "Marburg virus disease", 0.1),
    ("A98.4", "Ebola virus disease", 0.1),
    ("U04.9", "Severe acute respiratory syndrome, unspecified", 0.1),
    ("B97.2", "Middle East respiratory syndrome coronavirus", 0.1),
]

# (code, description, weight) -- admission-worthy diagnoses
IPD_ICD10 = [
    ("J18.9", "Pneumonia, unspecified organism", 14),
    ("K35.80", "Acute appendicitis, unspecified", 8),
    ("S72.00", "Fracture of neck of femur, unspecified", 6),
    ("I63.9", "Cerebral infarction, unspecified", 7),
    ("I21.9", "Acute myocardial infarction, unspecified", 5),
    ("A09", "Infectious gastroenteritis and colitis, unspecified", 10),
    ("O80", "Encounter for full-term uncomplicated delivery", 9),
    ("E11.65", "Type 2 diabetes mellitus with hyperglycemia", 7),
    ("N17.9", "Acute kidney failure, unspecified", 4),
    ("J44.1", "Chronic obstructive pulmonary disease with acute exacerbation", 6),
    ("K80.20", "Calculus of gallbladder without cholecystitis, w/o obstruction", 5),
    ("A41.9", "Sepsis, unspecified organism", 3),
    ("S06.0X0A", "Concussion without loss of consciousness, initial encounter", 4),
]

# (code, description, unit, unit_price) -- drug formulary
DRUGS = [
    ("D0001", "Paracetamol 500mg", "เม็ด", 1.0),
    ("D0002", "Amoxicillin 500mg", "แคปซูล", 2.5),
    ("D0003", "Omeprazole 20mg", "แคปซูล", 3.0),
    ("D0004", "Metformin 500mg", "เม็ด", 1.2),
    ("D0005", "Amlodipine 5mg", "เม็ด", 1.5),
    ("D0006", "Simvastatin 20mg", "เม็ด", 2.0),
    ("D0007", "Cetirizine 10mg", "เม็ด", 1.8),
    ("D0008", "Oral Rehydration Salt", "ซอง", 5.0),
    ("D0009", "Ibuprofen 400mg", "เม็ด", 1.3),
    ("D0010", "Normal Saline 0.9% 1000mL", "ถุง", 45.0),
    ("D0011", "Loratadine 10mg", "เม็ด", 2.2),
    ("D0012", "Enalapril 5mg", "เม็ด", 1.6),
    ("D0013", "Dexamethasone 0.5mg", "เม็ด", 1.1),
    ("D0014", "Salbutamol Inhaler", "หลอด", 120.0),
    ("D0015", "Vitamin B Complex", "เม็ด", 0.8),
]

MEDICAL_DC_OUTCOMES = ["หายเป็นปกติ"] * 70 + ["อาการดีขึ้น"] * 20 + ["ส่งต่อ"] * 7 + ["เสียชีวิต"] * 3
APPOINTMENT_COMMENTS = [""] * 5 + ["ลืมนัด", "ติดธุระ", "เปลี่ยนใจไปรักษาที่อื่น", "ไม่สบายเดินทางไม่ได้"]

N_PATIENTS = 4000
N_DOCTORS = 40


# ---------------------------------------------------------------------------
# Population
# ---------------------------------------------------------------------------

@dataclass
class Patient:
    hn: str
    name: str
    gender: str  # "M" | "F"
    birth_year: int
    phone: str
    has_nok: bool
    nok_name: str
    nok_phone: str

    def age_on(self, d: date) -> int:
        return max(0, min(99, d.year - self.birth_year))


@dataclass
class Doctor:
    name: str
    department: str


def _random_phone() -> str:
    return f"08{random.randint(10000000, 99999999)}"


def _random_name(gender: str) -> str:
    first = random.choice(FIRST_M if gender == "M" else FIRST_F)
    return f"{first} {random.choice(LAST)}"


def build_patients(n: int) -> list[Patient]:
    patients = []
    for i in range(1, n + 1):
        gender = "M" if random.random() < 0.49 else "F"
        birth_year = random.randint(START_DATE.year - 95, START_DATE.year - 0)
        has_nok = random.random() < 0.7
        nok_gender = "M" if random.random() < 0.5 else "F"
        patients.append(
            Patient(
                hn=f"HN{i:06d}",
                name=_random_name(gender),
                gender=gender,
                birth_year=birth_year,
                phone=_random_phone(),
                has_nok=has_nok,
                nok_name=_random_name(nok_gender) if has_nok else "",
                nok_phone=_random_phone() if has_nok else "",
            )
        )
    return patients


def build_doctors(n: int) -> list[Doctor]:
    doctors = []
    for _ in range(n):
        gender = "M" if random.random() < 0.55 else "F"
        honorific = "นพ." if gender == "M" else "พญ."
        name = f"{honorific}{_random_name(gender)}"
        doctors.append(Doctor(name=name, department=random.choice(DEPARTMENTS)))
    return doctors


PATIENTS = build_patients(N_PATIENTS)
# The top 15% of the registry are "frequent patients" (chronic follow-ups,
# repeat ER visits) and are weighted 6x more likely to be picked for any
# given visit -- this is what makes readmits/revisits emerge with
# realistic frequency instead of needing to be faked separately.
FREQUENT_CUTOFF = int(N_PATIENTS * 0.15)
PATIENT_WEIGHTS = [6.0 if i < FREQUENT_CUTOFF else 1.0 for i in range(N_PATIENTS)]

DOCTORS = build_doctors(N_DOCTORS)
DOCTORS_BY_DEPT: dict[str, list[Doctor]] = {}
for doc in DOCTORS:
    DOCTORS_BY_DEPT.setdefault(doc.department, []).append(doc)


def pick_patient() -> Patient:
    return random.choices(PATIENTS, weights=PATIENT_WEIGHTS, k=1)[0]


def pick_doctor_for_dept(dept: str) -> Doctor:
    pool = DOCTORS_BY_DEPT.get(dept) or DOCTORS
    return random.choice(pool)


def pick_opd_diagnosis() -> tuple[str, str]:
    codes = [c for c, _, _ in OPD_ICD10]
    weights = [w for _, _, w in OPD_ICD10]
    code = random.choices(codes, weights=weights, k=1)[0]
    desc = next(d for c, d, _ in OPD_ICD10 if c == code)
    return code, desc


def pick_ipd_diagnosis() -> tuple[str, str]:
    codes = [c for c, _, _ in IPD_ICD10]
    weights = [w for _, _, w in IPD_ICD10]
    code = random.choices(codes, weights=weights, k=1)[0]
    desc = next(d for c, d, _ in IPD_ICD10 if c == code)
    return code, desc


def fmt_date(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def fmt_time(t_minutes: int) -> str:
    t_minutes = max(0, min(23 * 60 + 59, t_minutes))
    return f"{t_minutes // 60:02d}:{t_minutes % 60:02d}"


def daterange(start: date, end: date):
    d = start
    while d <= end:
        yield d
        d += timedelta(days=1)


def los_days() -> int:
    r = random.random()
    if r < 0.55:
        return random.randint(1, 3)
    if r < 0.85:
        return random.randint(4, 8)
    if r < 0.97:
        return random.randint(9, 20)
    return random.randint(21, 45)


# ---------------------------------------------------------------------------
# Visit / admission objects
# ---------------------------------------------------------------------------

@dataclass
class OpdVisit:
    hn: str
    vn: str
    visit_date: date
    time_minutes: int
    department: str
    doctor: str
    icd10: str
    diagnosis: str
    payor: str
    dc_date: date
    patient: Patient
    is_revisit_of: "OpdVisit | None" = None
    revisit_kind: str | None = None  # "48hr" | "72hr" | None


@dataclass
class Admission:
    hn: str
    an: str
    admit_date: date
    discharge_date: date | None  # None if still admitted at END_DATE
    ward: str
    bed: str
    doctor: str
    icd10: str
    diagnosis: str
    payor: str
    nationality: str
    los: int
    total: int
    deposit: int
    balance: int
    patient: Patient
    is_readmit_of: "Admission | None" = None
    readmit_kind: str | None = None  # "24hr" | "28day" | None


opd_visits: list[OpdVisit] = []
admissions: list[Admission] = []

_vn_seq_by_day: dict[date, int] = {}
_an_seq_by_day: dict[date, int] = {}


def next_vn(d: date) -> str:
    seq = _vn_seq_by_day.get(d, 0) + 1
    _vn_seq_by_day[d] = seq
    be2 = (d.year + 543) % 100
    return f"{be2:02d}{d.month:02d}{d.day:02d}{seq:04d}"


def next_an(d: date) -> str:
    seq = _an_seq_by_day.get(d, 0) + 1
    _an_seq_by_day[d] = seq
    be2 = (d.year + 543) % 100
    return f"{be2:02d}{d.month:02d}{d.day:02d}{seq:03d}"


def make_opd_visit(patient: Patient, visit_date: date, *, is_revisit_of=None, revisit_kind=None) -> OpdVisit:
    department = random.choice(DEPARTMENTS)
    doctor = pick_doctor_for_dept(department)
    icd10, diagnosis = pick_opd_diagnosis()
    payor = random.choices(PAYORS, weights=PAYOR_W, k=1)[0]
    time_minutes = random.randint(8 * 60, 16 * 60)
    dc_date = visit_date if random.random() < 0.97 else visit_date + timedelta(days=1)
    visit = OpdVisit(
        hn=patient.hn,
        vn=next_vn(visit_date),
        visit_date=visit_date,
        time_minutes=time_minutes,
        department=department,
        doctor=doctor.name,
        icd10=icd10,
        diagnosis=diagnosis,
        payor=payor,
        dc_date=dc_date,
        patient=patient,
        is_revisit_of=is_revisit_of,
        revisit_kind=revisit_kind,
    )
    opd_visits.append(visit)
    return visit


def make_admission(patient: Patient, admit_date: date, *, is_readmit_of=None, readmit_kind=None) -> Admission:
    icd10, diagnosis = pick_ipd_diagnosis()
    payor = random.choices(PAYORS, weights=PAYOR_W, k=1)[0]
    ward = random.choice(WARDS)
    bed = f"{ward.split()[0][:3].upper()}-{random.randint(101, 420)}"
    doctor = pick_doctor_for_dept(random.choice(DEPARTMENTS))
    los = los_days()
    discharge_date = admit_date + timedelta(days=los)
    if discharge_date > END_DATE:
        discharge_date = None  # still admitted as of the end of this dataset
    total = los * random.randint(1200, 2200) + random.randint(500, 5000)
    deposit = int(total * random.uniform(0.3, 0.9))
    balance = max(0, total - deposit)
    admission = Admission(
        hn=patient.hn,
        an=next_an(admit_date),
        admit_date=admit_date,
        discharge_date=discharge_date,
        ward=ward,
        bed=bed,
        doctor=doctor.name,
        icd10=icd10,
        diagnosis=diagnosis,
        payor=payor,
        nationality=random.choice(NATIONALITIES),
        los=los,
        total=total,
        deposit=deposit,
        balance=balance,
        patient=patient,
        is_readmit_of=is_readmit_of,
        readmit_kind=readmit_kind,
    )
    admissions.append(admission)
    return admission


# ---------------------------------------------------------------------------
# Day-by-day simulation
# ---------------------------------------------------------------------------

print("Simulating day-by-day OPD visits and IPD admissions...")

for d in daterange(START_DATE, END_DATE):
    is_weekend = d.weekday() >= 5
    n_opd = random.randint(8, 18) if is_weekend else random.randint(20, 35)
    for _ in range(n_opd):
        make_opd_visit(pick_patient(), d)

    n_ipd = random.randint(1, 3) if is_weekend else random.randint(2, 6)
    for _ in range(n_ipd):
        make_admission(pick_patient(), d)

print(f"  base OPD visits: {len(opd_visits)}")
print(f"  base IPD admissions: {len(admissions)}")

# --- Inject intentional revisit cases (48hr / 72hr) ------------------------
base_opd_count = len(opd_visits)
n_48 = int(base_opd_count * 0.015)
n_72 = int(base_opd_count * 0.010)

for _ in range(n_48):
    prior = random.choice(opd_visits)
    gap = random.choice([1, 2])
    new_date = prior.visit_date + timedelta(days=gap)
    if new_date > END_DATE:
        continue
    make_opd_visit(prior.patient, new_date, is_revisit_of=prior, revisit_kind="48hr")

for _ in range(n_72):
    prior = random.choice(opd_visits[:base_opd_count])
    new_date = prior.visit_date + timedelta(days=3)
    if new_date > END_DATE:
        continue
    make_opd_visit(prior.patient, new_date, is_revisit_of=prior, revisit_kind="72hr")

print(f"  revisit cases injected: 48hr={n_48}, 72hr={n_72}")

# --- Inject intentional readmit cases (24hr / 28day) -----------------------
base_admission_count = len(admissions)
discharged_base = [a for a in admissions if a.discharge_date is not None]
n_readmit_24 = int(len(discharged_base) * 0.02)
n_readmit_28 = int(len(discharged_base) * 0.02)

for _ in range(n_readmit_24):
    prior = random.choice(discharged_base)
    gap = random.choice([0, 1])
    new_admit_date = prior.discharge_date + timedelta(days=gap)
    if new_admit_date > END_DATE:
        continue
    make_admission(prior.patient, new_admit_date, is_readmit_of=prior, readmit_kind="24hr")

for _ in range(n_readmit_28):
    prior = random.choice(discharged_base)
    gap = random.randint(2, 28)
    new_admit_date = prior.discharge_date + timedelta(days=gap)
    if new_admit_date > END_DATE:
        continue
    make_admission(prior.patient, new_admit_date, is_readmit_of=prior, readmit_kind="28day")

print(f"  readmit cases injected: 24hr={n_readmit_24}, 28day={n_readmit_28}")
print(f"  total OPD visits: {len(opd_visits)}")
print(f"  total IPD admissions: {len(admissions)}")

opd_visits.sort(key=lambda v: (v.visit_date, v.time_minutes))
admissions.sort(key=lambda a: a.admit_date)


# ---------------------------------------------------------------------------
# CSV writers -- one function per output file
# ---------------------------------------------------------------------------

def write_csv(filename: str, fieldnames: list[str], rows: list[dict]) -> None:
    path = OUT_DIR / filename
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)
    print(f"  wrote {filename}: {len(rows)} rows")


def write_outpatientstatistics():
    rows = []
    for i, v in enumerate(opd_visits, start=1):
        rows.append({
            "No.": i, "Date": fmt_date(v.visit_date), "HN": v.hn, "VN": v.vn,
            "Patient Name": v.patient.name, "Age": v.patient.age_on(v.visit_date),
            "Doctor": v.doctor, "Diagnosis": v.diagnosis, "ICD 10": v.icd10,
            "Payor": v.payor, "D/C Date": fmt_date(v.dc_date),
        })
    write_csv("outpatientstatistics.csv",
               ["No.", "Date", "HN", "VN", "Patient Name", "Age", "Doctor", "Diagnosis", "ICD 10", "Payor", "D/C Date"], rows)


def write_patient_waiting_time():
    rows = []
    for i, v in enumerate(opd_visits, start=1):
        regis = v.time_minutes
        arrived = regis + random.randint(0, 5)
        sent_to_doctor = arrived + random.randint(5, 45)
        wait_for_doctor = random.randint(2, 30)
        consult_start = sent_to_doctor + wait_for_doctor
        consult_end = consult_start + random.randint(5, 20)
        medical_discharge = consult_end + random.randint(1, 10)
        wait_for_billing = random.randint(2, 30)
        financial_discharge = medical_discharge + wait_for_billing
        wait_for_pharmacy = random.randint(3, 40)
        medicine_dispense = financial_discharge + wait_for_pharmacy
        rows.append({
            "No": i, "Visit Date": fmt_date(v.visit_date), "Patient ID": v.hn, "Patient Name": v.patient.name,
            "Regis.": fmt_time(regis), "Arrived": fmt_time(arrived), "Sent To Doctor": fmt_time(sent_to_doctor),
            "Consult Start": fmt_time(consult_start), "Consult End": fmt_time(consult_end),
            "Medical Discharge": fmt_time(medical_discharge), "Financial Discharge": fmt_time(financial_discharge),
            "Medicine Dispense": fmt_time(medicine_dispense), "Wait For Doctor": wait_for_doctor,
            "Wait For Billing (mins)": wait_for_billing, "Wait For Pharmacy": wait_for_pharmacy,
        })
    write_csv("patientwaitingtimestatisticsop.csv",
               ["No", "Visit Date", "Patient ID", "Patient Name", "Regis.", "Arrived", "Sent To Doctor",
                "Consult Start", "Consult End", "Medical Discharge", "Financial Discharge", "Medicine Dispense",
                "Wait For Doctor", "Wait For Billing (mins)", "Wait For Pharmacy"], rows)


def write_referoutstatistic():
    rows = []
    sample = [v for v in opd_visits if random.random() < 0.05]
    for i, v in enumerate(sample, start=1):
        refer_date = v.visit_date + timedelta(days=random.randint(0, 2))
        category = random.choices(REFER_CATEGORY, weights=REFER_CATEGORY_W, k=1)[0]
        rows.append({
            "No.": i, "Visit Date": fmt_date(v.visit_date), "HN": v.hn, "VN/AN": v.vn,
            "Refer To": random.choice(REFER_TO_HOSPITALS), "Refer From": HOSPITAL_NAME,
            "Refer to Doctor": v.doctor, "Refer Date": fmt_date(refer_date),
            "Refer Category": category, "Cause": random.choice(REFER_CAUSES),
        })
    write_csv("referoutstatistic.csv",
               ["No.", "Visit Date", "HN", "VN/AN", "Refer To", "Refer From", "Refer to Doctor", "Refer Date",
                "Refer Category", "Cause"], rows)


def write_revisit_48hr():
    rows = []
    cases = [v for v in opd_visits if v.revisit_kind == "48hr"]
    for i, v in enumerate(cases, start=1):
        prior = v.is_revisit_of
        rows.append({
            "No.": i, "LastVisitDate": fmt_date(prior.visit_date), "LastDichargeDate": fmt_date(prior.dc_date),
            "HN": v.hn, "VN": v.vn, "PatientName": v.patient.name, "Age": v.patient.age_on(v.visit_date),
            "CurrentDiag": v.diagnosis, "LastDiag": prior.diagnosis,
        })
    write_csv("Revisit48Hr.csv",
               ["No.", "LastVisitDate", "LastDichargeDate", "HN", "VN", "PatientName", "Age", "CurrentDiag", "LastDiag"], rows)


def write_revisit_72hr():
    rows = []
    cases = [v for v in opd_visits if v.revisit_kind == "72hr"]
    for i, v in enumerate(cases, start=1):
        prior = v.is_revisit_of
        rows.append({
            "No": i, "Revisit VN": v.vn, "Revisit Date": fmt_date(v.visit_date),
            "LastVisitDate": fmt_date(prior.visit_date), "LastDichargeDate": fmt_date(prior.dc_date),
            "HN": v.hn, "PatientName": v.patient.name, "Revisit Department": v.department,
            "Age": v.patient.age_on(v.visit_date), "PatientContact": v.patient.phone,
            "Ward": random.choice(WARDS), "Bed": f"{random.choice(WARDS).split()[0][:3].upper()}-{random.randint(101, 420)}",
        })
    write_csv("Revisit72Hr.csv",
               ["No", "Revisit VN", "Revisit Date", "LastVisitDate", "LastDichargeDate", "HN", "PatientName",
                "Revisit Department", "Age", "PatientContact", "Ward", "Bed"], rows)


# --- Appointments -----------------------------------------------------------

STATUS_CHOICES = ["confirmed", "completed", "cancelled", "no-show", "pending"]
STATUS_W = [0.30, 0.40, 0.10, 0.15, 0.05]

appointment_rows = []  # each: dict with all fields needed by all 3 appointment-shaped files


def build_appointments():
    sample = [v for v in opd_visits if random.random() < 0.25]
    for v in sample:
        gap = random.randint(3, 60)
        appt_date = v.visit_date + timedelta(days=gap)
        if appt_date > END_DATE:
            continue
        status = random.choices(STATUS_CHOICES, weights=STATUS_W, k=1)[0]
        appt_time = random.randint(8 * 60, 16 * 60)
        comment = random.choice(APPOINTMENT_COMMENTS) if status in ("no-show", "cancelled") else ""
        appointment_rows.append({
            "date": appt_date, "time_minutes": appt_time, "patient": v.patient,
            "status": status, "comment": comment, "doctor": v.doctor,
        })
    appointment_rows.sort(key=lambda r: (r["date"], r["time_minutes"]))


def write_appointment_list():
    rows = []
    for i, r in enumerate(appointment_rows, start=1):
        p: Patient = r["patient"]
        rows.append({
            "no.": i, "date": fmt_date(r["date"]), "time": fmt_time(r["time_minutes"]), "hn": p.hn,
            "gender": p.gender, "age": p.age_on(r["date"]), "name": p.name, "phone": p.phone,
            "nok phone": p.nok_phone, "nok name": p.nok_name, "status": r["status"], "comment": r["comment"],
        })
    write_csv("appointmentlist.csv",
               ["no.", "date", "time", "hn", "gender", "age", "name", "phone", "nok phone", "nok name", "status", "comment"], rows)


def write_appointment_list_noshow():
    rows = []
    noshow = [r for r in appointment_rows if r["status"] == "no-show"]
    for i, r in enumerate(noshow, start=1):
        p: Patient = r["patient"]
        rows.append({
            "No": i, "Date": fmt_date(r["date"]), "Time": fmt_time(r["time_minutes"]), "HN": p.hn,
            "Gender": p.gender, "Age": p.age_on(r["date"]), "Name": p.name, "Phone": p.phone,
            "Nok Phone": p.nok_phone, "Nok Name": p.nok_name, "status": r["status"], "Comments": r["comment"],
        })
    write_csv("appointmentlist_noshow.csv",
               ["No", "Date", "Time", "HN", "Gender", "Age", "Name", "Phone", "Nok Phone", "Nok Name", "status", "Comments"], rows)


def write_appointment_not_arrive():
    rows = []
    noshow = [r for r in appointment_rows if r["status"] == "no-show"]
    for i, r in enumerate(noshow, start=1):
        p: Patient = r["patient"]
        rows.append({
            "No.": i, "AppointmentDate": fmt_date(r["date"]), "HN": p.hn, "PatientName": p.name,
            "MobilePhone": p.phone, "Careprovider": r["doctor"], "Status": r["status"], "Comment": r["comment"],
        })
    write_csv("appointmentisnotarrive.csv",
               ["No.", "AppointmentDate", "HN", "PatientName", "MobilePhone", "Careprovider", "Status", "Comment"], rows)


# --- Inpatient ---------------------------------------------------------------

def write_patient_on_wards():
    rows = []
    for i, a in enumerate(admissions, start=1):
        rows.append({
            "No": i, "Date": fmt_date(a.admit_date), "HN": a.hn, "AN": a.an, "Patient Name": a.patient.name,
            "Age": a.patient.age_on(a.admit_date), "Doctor": a.doctor, "Diagnosis": a.diagnosis, "ICD10": a.icd10,
            "Payor": a.payor, "Nationality": a.nationality, "Bed": a.bed, "LOS": a.los,
            "Total": a.total, "Deposit": a.deposit, "Balance": a.balance,
        })
    write_csv("patientonwards.csv",
               ["No", "Date", "HN", "AN", "Patient Name", "Age", "Doctor", "Diagnosis", "ICD10", "Payor",
                "Nationality", "Bed", "LOS", "Total", "Deposit", "Balance"], rows)


def write_discharged_patient_list():
    rows = []
    discharged = [a for a in admissions if a.discharge_date is not None]
    for i, a in enumerate(discharged, start=1):
        rows.append({
            "No.": i, "Admitted Date": fmt_date(a.admit_date), "Bed": a.bed, "HN": a.hn, "AN": a.an,
            "Patient Name": a.patient.name, "Age/Sex": f"{a.patient.age_on(a.admit_date)}/{a.patient.gender}",
            "Patient Contact": a.patient.phone, "Careprovider": a.doctor,
            "Medical D/C": random.choice(MEDICAL_DC_OUTCOMES), "Discharged Date": fmt_date(a.discharge_date),
            "LOS": a.los, "Diagnosis": a.diagnosis,
        })
    write_csv("dischargedpatientlist.csv",
               ["No.", "Admitted Date", "Bed", "HN", "AN", "Patient Name", "Age/Sex", "Patient Contact",
                "Careprovider", "Medical D/C", "Discharged Date", "LOS", "Diagnosis"], rows)


def write_readmit_24hr():
    rows = []
    cases = [a for a in admissions if a.readmit_kind == "24hr"]
    for i, a in enumerate(cases, start=1):
        prior = a.is_readmit_of
        rows.append({
            "No.": i, "LastVisitDate": fmt_date(prior.admit_date), "LastDichargeDate": fmt_date(prior.discharge_date),
            "HN": a.hn, "VN": next_vn(a.admit_date), "PatientName": a.patient.name,
            "Age": a.patient.age_on(a.admit_date), "PatientContact": a.patient.phone,
            "Ward": a.ward, "Bed": a.bed,
        })
    write_csv("readmit24hr.csv",
               ["No.", "LastVisitDate", "LastDichargeDate", "HN", "VN", "PatientName", "Age", "PatientContact",
                "Ward", "Bed"], rows)


def write_readmit_28day():
    rows = []
    cases = [a for a in admissions if a.readmit_kind == "28day"]
    for i, a in enumerate(cases, start=1):
        prior = a.is_readmit_of
        rows.append({
            "No.": i, "LastVisitDate": fmt_date(prior.admit_date), "LastDichargeDate": fmt_date(prior.discharge_date),
            "CurrentVisitDate": fmt_date(a.admit_date), "HN": a.hn, "AN": a.an, "PatientName": a.patient.name,
            "Age": a.patient.age_on(a.admit_date), "Mobile Phone": a.patient.phone, "Diagnosis": a.diagnosis,
        })
    write_csv("readmit28day.csv",
               ["No.", "LastVisitDate", "LastDichargeDate", "CurrentVisitDate", "HN", "AN", "PatientName", "Age",
                "Mobile Phone", "Diagnosis"], rows)


# --- Aggregates, computed FROM the detail data above, not independently ----

def write_topdiagnosisreport():
    counts = Counter(v.icd10 for v in opd_visits)
    desc_by_code = {c: d for c, d, _ in OPD_ICD10}
    ranked = counts.most_common()
    rows = [{"No.": i, "Code": code, "Problem": desc_by_code[code], "Total": total}
             for i, (code, total) in enumerate(ranked, start=1)]
    write_csv("topdiagnosisreport.csv", ["No.", "Code", "Problem", "Total"], rows)


def write_top10_diagnosis_ipd():
    counts = Counter(a.icd10 for a in admissions)
    desc_by_code = {c: d for c, d, _ in IPD_ICD10}
    ranked = counts.most_common(10)
    rows = [{"No": i, "Code": code, "Problem": desc_by_code[code], "Total": total}
             for i, (code, total) in enumerate(ranked, start=1)]
    write_csv("top10diagnosisrforipd.csv", ["No", "Code", "Problem", "Total"], rows)


def write_drugdispense():
    n_total_events = len(opd_visits) + len(admissions)
    n_lines = int(n_total_events * 1.3)
    rows = []
    for _ in range(n_lines):
        code, name, unit, price = random.choice(DRUGS)
        qty = random.randint(1, 60)
        value = round(qty * price, 2)
        cost = round(value * random.uniform(0.4, 0.7), 2)
        department = random.choice(DEPARTMENTS)
        rows.append({
            "ชื่อยา": name, "รหัสยา": code, "จำนวน": qty, "หน่วย": unit, "มูลค่า": value, "ต้นทุน": cost,
            "service point": SERVICE_POINT_FOR_DEPT.get(department, "OPD-MED"),
            "payor plan": random.choices(PAYORS, weights=PAYOR_W, k=1)[0],
            "agreement plan": random.choices(AGREEMENT_PLANS, weights=AGREEMENT_PLAN_W, k=1)[0],
        })
    write_csv("drugdispense_by_benefits.csv",
               ["ชื่อยา", "รหัสยา", "จำนวน", "หน่วย", "มูลค่า", "ต้นทุน", "service point", "payor plan", "agreement plan"], rows)


REVENUE_HEADER = ["ลำดับที่", "ชื่อสิทธิ์การรักษา (PAYORS)", "จำนวนคนไข้ทั้งหมด", "รายได้ทั้งหมด"]


def _report_months(n: int) -> list[date]:
    """Last n calendar months ending at END_DATE's month, each as that
    month's first day -- these files have no date column of their own
    (see rules.yaml's requires_report_month), one per real export."""
    months = []
    y, m = END_DATE.year, END_DATE.month
    for _ in range(n):
        months.append(date(y, m, 1))
        m -= 1
        if m == 0:
            m = 12
            y -= 1
    return list(reversed(months))


def write_revenue_by_payor():
    """revenuebypayoropd.csv / revenuebypayoripd.csv: a monthly export of
    patient count + revenue per payor. Real exports arrive one month at a
    time, named e.g. revenuebypayoropd_2026-11.csv -- the month itself is
    NOT read from this filename (see upload-web's month field); it's only
    there so process_and_upload_revenue.py can tell each mock file apart
    and pick the right month to type into that field.

    Scaled against each month's actual OPD visit / IPD admission counts
    (not independent random noise) so a dip in real visits shows up as a
    dip in revenue too, with OPD revenue-per-patient much lower than IPD's.
    """
    opd_counts = Counter(date(v.visit_date.year, v.visit_date.month, 1) for v in opd_visits)
    ipd_counts = Counter(date(a.admit_date.year, a.admit_date.month, 1) for a in admissions)

    for month in _report_months(12):
        for kind, counts, revenue_per_patient in (
            ("opd", opd_counts, (800, 2200)),
            ("ipd", ipd_counts, (15000, 42000)),
        ):
            total_patients = counts.get(month, 0)
            if total_patients == 0:
                continue
            # Split the month's real visit/admission count across payors
            # by the same weights used elsewhere, with a little noise so
            # it isn't a mechanically exact split.
            shares = [max(0.0, w + random.uniform(-0.01, 0.01)) for w in PAYOR_W]
            share_sum = sum(shares)
            rows = []
            remaining = total_patients
            for i, (payor, share) in enumerate(zip(PAYORS, shares), start=1):
                if i == len(PAYORS):
                    patient_count = remaining
                else:
                    patient_count = round(total_patients * share / share_sum)
                    patient_count = min(patient_count, remaining)
                remaining -= patient_count
                if patient_count <= 0:
                    continue
                avg_revenue = random.uniform(*revenue_per_patient)
                total_revenue = round(patient_count * avg_revenue, 2)
                rows.append({
                    "ลำดับที่": len(rows) + 1,
                    "ชื่อสิทธิ์การรักษา (PAYORS)": payor,
                    "จำนวนคนไข้ทั้งหมด": patient_count,
                    "รายได้ทั้งหมด": total_revenue,
                })
            write_csv(f"revenuebypayor{kind}_{month.isoformat()[:7]}.csv", REVENUE_HEADER, rows)


# ---------------------------------------------------------------------------
# Run everything
# ---------------------------------------------------------------------------

print("\nBuilding appointments from a sample of OPD visits...")
build_appointments()
print(f"  appointments: {len(appointment_rows)}")

print("\nWriting output files...")
write_outpatientstatistics()
write_patient_waiting_time()
write_referoutstatistic()
write_revisit_48hr()
write_revisit_72hr()
write_appointment_list()
write_appointment_list_noshow()
write_appointment_not_arrive()
write_patient_on_wards()
write_discharged_patient_list()
write_readmit_24hr()
write_readmit_28day()
write_topdiagnosisreport()
write_top10_diagnosis_ipd()
write_drugdispense()
write_revenue_by_payor()

print("\nDone.")
