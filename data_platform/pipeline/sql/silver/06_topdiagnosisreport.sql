CREATE TABLE IF NOT EXISTS silver.topdiagnosisreport (
    `no` INT,
    `code` VARCHAR(16),
    `problem` VARCHAR(255),
    `total` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.topdiagnosisreport;

INSERT INTO silver.topdiagnosisreport (`no`, `code`, `problem`, `total`)
SELECT
    CAST(`no` AS UNSIGNED),
    NULLIF(`code`, ''),
    NULLIF(`problem`, ''),
    CAST(`total` AS UNSIGNED)
FROM bronze.topdiagnosisreport;
