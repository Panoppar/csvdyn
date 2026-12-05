CREATE TABLE IF NOT EXISTS silver.patient_on_wards (
    `no` INT,
    `date` DATE,
    `hn` CHAR(64),
    `an` CHAR(64),
    `age` VARCHAR(10),
    `icd10` VARCHAR(16),
    `payor` VARCHAR(32),
    `nationality` VARCHAR(32),
    `bed` VARCHAR(32),
    `los` INT,
    `total` DECIMAL(12,2),
    `deposit` DECIMAL(12,2),
    `balance` DECIMAL(12,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.patient_on_wards;

INSERT INTO silver.patient_on_wards
    (`no`, `date`, `hn`, `an`, `age`, `icd10`, `payor`, `nationality`, `bed`, `los`, `total`, `deposit`, `balance`)
SELECT
    CAST(`no` AS UNSIGNED),
    STR_TO_DATE(`date`, '%d/%m/%Y'),
    NULLIF(`hn`, ''),
    NULLIF(`an`, ''),
    NULLIF(`age`, ''),
    NULLIF(`icd10`, ''),
    NULLIF(`payor`, ''),
    NULLIF(`nationality`, ''),
    NULLIF(`bed`, ''),
    CAST(`los` AS UNSIGNED),
    CAST(`total` AS DECIMAL(12,2)),
    CAST(`deposit` AS DECIMAL(12,2)),
    CAST(`balance` AS DECIMAL(12,2))
FROM bronze.patient_on_wards;
