-- Same note as topdiagnosisreport: this is the hospital's own
-- pre-aggregated report file, already a summary before csvdyn saw it.
CREATE TABLE IF NOT EXISTS gold.top10_diagnosis_ipd (
    `no` INT,
    `code` VARCHAR(16),
    `problem` VARCHAR(255),
    `total` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.top10_diagnosis_ipd;

INSERT INTO gold.top10_diagnosis_ipd (`no`, `code`, `problem`, `total`)
SELECT `no`, `code`, `problem`, `total`
FROM silver.top10_diagnosis_ipd;
