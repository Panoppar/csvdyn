-- The hospital's own OPD top-diagnosis report, already aggregated at the source.
DROP TABLE IF EXISTS gold.agg_top_diagnosis_opd;

CREATE TABLE gold.agg_top_diagnosis_opd (
    `no` INT,
    `code` VARCHAR(16),
    `problem` VARCHAR(255),
    `total` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.agg_top_diagnosis_opd (`no`, `code`, `problem`, `total`)
SELECT `no`, `code`, `problem`, `total`
FROM silver.topdiagnosisreport;
