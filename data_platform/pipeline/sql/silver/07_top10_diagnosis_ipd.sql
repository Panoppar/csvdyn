CREATE TABLE IF NOT EXISTS silver.top10_diagnosis_ipd (
    `no` INT,
    `code` VARCHAR(16),
    `problem` VARCHAR(255),
    `total` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.top10_diagnosis_ipd;

INSERT INTO silver.top10_diagnosis_ipd (`no`, `code`, `problem`, `total`)
SELECT
    CAST(`no` AS UNSIGNED),
    NULLIF(`code`, ''),
    NULLIF(`problem`, ''),
    CAST(`total` AS UNSIGNED)
FROM bronze.top10_diagnosis_ipd;
