-- DROP + CREATE (not CREATE IF NOT EXISTS + TRUNCATE) so a schema
-- change here always takes effect on the next rebuild -- silver is a
-- full TRUNCATE+INSERT SELECT rebuild every run anyway, so dropping
-- the table loses nothing that INSERT SELECT doesn't immediately
-- restore from bronze.
DROP TABLE IF EXISTS silver.patient_on_wards;

CREATE TABLE silver.patient_on_wards (
    `no` INT,
    `date` DATE,
    `hn` CHAR(64),
    `an` CHAR(64),
    `age` VARCHAR(10),
    `icd10` VARCHAR(16),
    `payor` VARCHAR(64),
    `nationality` VARCHAR(32),
    `bed` VARCHAR(32),
    `los` INT,
    `total` DECIMAL(12,2),
    `deposit` DECIMAL(12,2),
    `balance` DECIMAL(12,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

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
