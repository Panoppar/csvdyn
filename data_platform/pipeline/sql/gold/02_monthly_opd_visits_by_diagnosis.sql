-- Monthly OPD visit trend per ICD-10 code. The diagnosis TEXT isn't
-- available here (silver.outpatientstatistics only carries the icd10
-- code; see gold.opd_diagnosis_frequency for human-readable labels from
-- the hospital's own pre-aggregated topdiagnosisreport instead).
CREATE TABLE IF NOT EXISTS gold.monthly_opd_visits_by_diagnosis (
    `month` CHAR(7),
    `icd10` VARCHAR(16),
    `visit_count` INT,
    PRIMARY KEY (`month`, `icd10`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.monthly_opd_visits_by_diagnosis;

INSERT INTO gold.monthly_opd_visits_by_diagnosis (`month`, `icd10`, `visit_count`)
SELECT DATE_FORMAT(`date`, '%Y-%m'), `icd10`, COUNT(*)
FROM silver.outpatientstatistics
WHERE `icd10` IS NOT NULL
GROUP BY DATE_FORMAT(`date`, '%Y-%m'), `icd10`;
