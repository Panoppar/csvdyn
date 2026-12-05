-- This is the hospital's own pre-aggregated report file -- it was
-- already a summary at the source, before csvdyn ever saw it. Copying
-- it through as-is is not "aggregating in gold": there is no more
-- granular version of this particular file to fall back to.
CREATE TABLE IF NOT EXISTS gold.topdiagnosisreport (
    `no` INT,
    `code` VARCHAR(16),
    `problem` VARCHAR(255),
    `total` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.topdiagnosisreport;

INSERT INTO gold.topdiagnosisreport (`no`, `code`, `problem`, `total`)
SELECT `no`, `code`, `problem`, `total`
FROM silver.topdiagnosisreport;
