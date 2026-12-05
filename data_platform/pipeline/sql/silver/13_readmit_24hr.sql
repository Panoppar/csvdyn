CREATE TABLE IF NOT EXISTS silver.readmit_24hr (
    `no` INT,
    `last_visit_date` DATE,
    `last_discharge_date` DATE,
    `hn` CHAR(64),
    `vn` CHAR(64),
    `age` VARCHAR(10),
    `ward` VARCHAR(64),
    `bed` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.readmit_24hr;

INSERT INTO silver.readmit_24hr
    (`no`, `last_visit_date`, `last_discharge_date`, `hn`, `vn`, `age`, `ward`, `bed`)
SELECT
    CAST(`no` AS UNSIGNED),
    STR_TO_DATE(`last_visit_date`, '%d/%m/%Y'),
    STR_TO_DATE(`last_discharge_date`, '%d/%m/%Y'),
    NULLIF(`hn`, ''),
    NULLIF(`vn`, ''),
    NULLIF(`age`, ''),
    NULLIF(`ward`, ''),
    NULLIF(`bed`, '')
FROM bronze.readmit_24hr;
