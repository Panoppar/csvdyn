-- Diagnosis dimension: every ICD-10 code the hospital's data uses.
-- description comes from dim_icd10 (CMS). opd_problem / ipd_problem are the labels
-- from the hospital's own top-diagnosis reports, the only hospital wording that
-- survives de-identification; codes outside those reports are NULL.
DROP TABLE IF EXISTS gold.dim_diagnosis;

CREATE TABLE gold.dim_diagnosis (
    `icd10` VARCHAR(16) PRIMARY KEY,
    `description` VARCHAR(500),
    `opd_problem` VARCHAR(255),
    `ipd_problem` VARCHAR(255)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.dim_diagnosis (`icd10`, `description`, `opd_problem`, `ipd_problem`)
SELECT c.icd10, i.`description`, o.`problem`, p.`problem`
FROM (
    SELECT `icd10` FROM silver.outpatientstatistics WHERE `icd10` IS NOT NULL
    UNION SELECT `icd10` FROM silver.patient_on_wards WHERE `icd10` IS NOT NULL
    UNION SELECT `code` FROM silver.topdiagnosisreport WHERE `code` IS NOT NULL
    UNION SELECT `code` FROM silver.top10_diagnosis_ipd WHERE `code` IS NOT NULL
) c
LEFT JOIN gold.dim_icd10 i ON i.`icd10` = c.icd10
LEFT JOIN (SELECT `code`, MAX(`problem`) AS problem FROM silver.topdiagnosisreport GROUP BY `code`) o ON o.`code` = c.icd10
LEFT JOIN (SELECT `code`, MAX(`problem`) AS problem FROM silver.top10_diagnosis_ipd GROUP BY `code`) p ON p.`code` = c.icd10;
