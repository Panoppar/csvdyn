-- Human-readable OPD diagnosis frequency, straight from the hospital's
-- own pre-aggregated report file (topdiagnosisreport.csv) -- used
-- instead of recomputing from patient-level rows because that's the
-- only place a description ("Problem") survives de-identification;
-- patient-level outpatientstatistics only retains the bare icd10 code.
CREATE TABLE IF NOT EXISTS gold.opd_diagnosis_frequency (
    `rank` INT PRIMARY KEY,
    `code` VARCHAR(16),
    `problem` VARCHAR(255),
    `total_visits` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.opd_diagnosis_frequency;

INSERT INTO gold.opd_diagnosis_frequency (`rank`, `code`, `problem`, `total_visits`)
SELECT `no`, `code`, `problem`, `total`
FROM silver.topdiagnosisreport;
