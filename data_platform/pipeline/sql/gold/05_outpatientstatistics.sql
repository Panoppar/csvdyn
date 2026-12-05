-- Row-level, one row per OPD visit. `problem` is a per-row enrichment
-- join (not an aggregation) against the hospital's own pre-aggregated
-- topdiagnosisreport, which is the only place a human-readable
-- diagnosis label survives de-identification -- outpatientstatistics'
-- own Diagnosis text column is dropped by its csvdyn rule. Codes
-- outside that report have no description available and are left NULL.
CREATE TABLE IF NOT EXISTS gold.outpatientstatistics (
    `no` INT,
    `date` DATE,
    `hn` CHAR(64),
    `vn` CHAR(64),
    `age` VARCHAR(10),
    `icd10` VARCHAR(16),
    `problem` VARCHAR(255),
    `payor` VARCHAR(32),
    `dc_date` DATE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.outpatientstatistics;

INSERT INTO gold.outpatientstatistics (`no`, `date`, `hn`, `vn`, `age`, `icd10`, `problem`, `payor`, `dc_date`)
SELECT o.`no`, o.`date`, o.`hn`, o.`vn`, o.`age`, o.`icd10`, d.`problem`, o.`payor`, o.`dc_date`
FROM silver.outpatientstatistics o
LEFT JOIN silver.topdiagnosisreport d ON d.`code` = o.`icd10`;
