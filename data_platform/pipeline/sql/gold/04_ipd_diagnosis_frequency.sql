-- Same idea as gold.opd_diagnosis_frequency, for the inpatient side,
-- from the hospital's own top10diagnosisrforipd.csv.
CREATE TABLE IF NOT EXISTS gold.ipd_diagnosis_frequency (
    `rank` INT PRIMARY KEY,
    `code` VARCHAR(16),
    `problem` VARCHAR(255),
    `total_admissions` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.ipd_diagnosis_frequency;

INSERT INTO gold.ipd_diagnosis_frequency (`rank`, `code`, `problem`, `total_admissions`)
SELECT `no`, `code`, `problem`, `total`
FROM silver.top10_diagnosis_ipd;
