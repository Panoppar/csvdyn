-- The hospital's own IPD top-diagnosis report, already aggregated at the source.
DROP TABLE IF EXISTS gold.agg_top_diagnosis_ipd;

CREATE TABLE gold.agg_top_diagnosis_ipd (
    `no` INT,
    `code` VARCHAR(16),
    `problem` VARCHAR(255),
    `total` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.agg_top_diagnosis_ipd (`no`, `code`, `problem`, `total`)
SELECT `no`, `code`, `problem`, `total`
FROM silver.top10_diagnosis_ipd;
