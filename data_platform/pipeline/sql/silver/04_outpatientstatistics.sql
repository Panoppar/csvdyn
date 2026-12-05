CREATE TABLE IF NOT EXISTS silver.outpatientstatistics (
    `no` INT,
    `date` DATE,
    `hn` CHAR(64),
    `vn` CHAR(64),
    `age` VARCHAR(10),
    `icd10` VARCHAR(16),
    `payor` VARCHAR(32),
    `dc_date` DATE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.outpatientstatistics;

INSERT INTO silver.outpatientstatistics (`no`, `date`, `hn`, `vn`, `age`, `icd10`, `payor`, `dc_date`)
SELECT
    CAST(`no` AS UNSIGNED),
    STR_TO_DATE(`date`, '%d/%m/%Y'),
    NULLIF(`hn`, ''),
    NULLIF(`vn`, ''),
    NULLIF(`age`, ''),
    NULLIF(`icd10`, ''),
    NULLIF(`payor`, ''),
    STR_TO_DATE(`dc_date`, '%d/%m/%Y')
FROM bronze.outpatientstatistics;
