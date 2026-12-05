CREATE TABLE IF NOT EXISTS silver.revisit_72hr (
    `no` INT,
    `revisit_vn` CHAR(64),
    `revisit_date` DATE,
    `last_visit_date` DATE,
    `last_discharge_date` DATE,
    `hn` CHAR(64),
    `revisit_department` VARCHAR(64),
    `age` VARCHAR(10),
    `ward` VARCHAR(64),
    `bed` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.revisit_72hr;

INSERT INTO silver.revisit_72hr
    (`no`, `revisit_vn`, `revisit_date`, `last_visit_date`, `last_discharge_date`, `hn`, `revisit_department`, `age`, `ward`, `bed`)
SELECT
    CAST(`no` AS UNSIGNED),
    NULLIF(`revisit_vn`, ''),
    STR_TO_DATE(`revisit_date`, '%d/%m/%Y'),
    STR_TO_DATE(`last_visit_date`, '%d/%m/%Y'),
    STR_TO_DATE(`last_discharge_date`, '%d/%m/%Y'),
    NULLIF(`hn`, ''),
    NULLIF(`revisit_department`, ''),
    NULLIF(`age`, ''),
    NULLIF(`ward`, ''),
    NULLIF(`bed`, '')
FROM bronze.revisit_72hr;
