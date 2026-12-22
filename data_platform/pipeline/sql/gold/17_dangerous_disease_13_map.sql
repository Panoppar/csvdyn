-- Static reference tables for the 13 "โรคติดต่ออันตราย" (dangerous communicable
-- diseases) that bypass the 506-code numbering and are reported by
-- ICD-10 directly, per the Communicable Disease Act B.E. 2558. Kept as
-- its own catalog/map pair (same pattern as disease_506_*) rather than
-- folded into the 506 tables, since these are a distinct report
-- category, not 506 codes themselves.
--
-- 3 of the 13 (Nipah virus disease, Hendra virus disease, XDR-TB) have
-- no ICD-10 code assigned in Thailand's coding system at all -- they
-- are in the catalog (so they always appear) but have zero rows in the
-- map, so their case counts will always read 0 until/unless a code is
-- assigned. That's a correct reflection of reality, not a bug.
CREATE TABLE IF NOT EXISTS gold.dangerous_disease_catalog (
    `disease_id` TINYINT PRIMARY KEY,
    `name_en` VARCHAR(255),
    `name_th` VARCHAR(255)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS gold.dangerous_disease_icd10_map (
    `icd10` VARCHAR(16) PRIMARY KEY,
    `disease_id` TINYINT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.dangerous_disease_icd10_map;
TRUNCATE TABLE gold.dangerous_disease_catalog;

INSERT INTO gold.dangerous_disease_catalog (`disease_id`, `name_en`, `name_th`) VALUES
    (1, 'Plague', 'กาฬโรค'),
    (2, 'Smallpox', 'ไข้ทรพิษ'),
    (3, 'Crimean-Congo Hemorrhagic Fever', 'ไข้เลือดออกไครเมียนคองโก'),
    (4, 'West Nile Fever', 'ไข้เวสต์ไนล์'),
    (5, 'Yellow Fever', 'ไข้เหลือง'),
    (6, 'Lassa Fever', 'โรคไข้ลัสซา'),
    (7, 'Nipah Virus Disease', 'โรคติดเชื้อไวรัสนิปาห์'),
    (8, 'Marburg Virus Disease', 'โรคติดเชื้อไวรัสมาร์บวร์ก'),
    (9, 'Ebola Virus Disease', 'โรคติดเชื้อไวรัสอีโบลา'),
    (10, 'Hendra Virus Disease', 'โรคติดเชื้อไวรัสเฮนดรา'),
    (11, 'Severe Acute Respiratory Syndrome (SARS)', 'โรคทางเดินหายใจเฉียบพลันรุนแรง (ซาร์ส)'),
    (12, 'Middle East Respiratory Syndrome (MERS)', 'โรคทางเดินหายใจตะวันออกกลาง (เมอร์ส)'),
    (13, 'Extensively Drug-Resistant TB (XDR-TB)', 'วัณโรคดื้อยาหลายขนานชนิดรุนแรงมาก');

INSERT INTO gold.dangerous_disease_icd10_map (`icd10`, `disease_id`) VALUES
    ('A20.0', 1),
    ('A20.1', 1),
    ('A20.2', 1),
    ('A20.3', 1),
    ('A20.7', 1),
    ('A20.8', 1),
    ('A20.9', 1),
    ('B03', 2),
    ('A98.0', 3),
    ('A92.3', 4),
    ('A95.0', 5),
    ('A95.1', 5),
    ('A95.9', 5),
    ('A96.2', 6),
    ('A98.3', 8),
    ('A98.4', 9),
    ('U04.9', 11),
    ('B97.2', 12);
