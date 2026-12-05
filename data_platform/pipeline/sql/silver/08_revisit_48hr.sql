CREATE TABLE IF NOT EXISTS silver.revisit_48hr (
    `no` INT,
    `last_visit_date` DATE,
    `last_discharge_date` DATE,
    `hn` CHAR(64),
    `vn` CHAR(64),
    `age` VARCHAR(10),
    `current_diag` VARCHAR(255),
    `last_diag` VARCHAR(255)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.revisit_48hr;

INSERT INTO silver.revisit_48hr
    (`no`, `last_visit_date`, `last_discharge_date`, `hn`, `vn`, `age`, `current_diag`, `last_diag`)
SELECT
    CAST(`no` AS UNSIGNED),
    STR_TO_DATE(`last_visit_date`, '%d/%m/%Y'),
    STR_TO_DATE(`last_discharge_date`, '%d/%m/%Y'),
    NULLIF(`hn`, ''),
    NULLIF(`vn`, ''),
    NULLIF(`age`, ''),
    NULLIF(`current_diag`, ''),
    NULLIF(`last_diag`, '')
FROM bronze.revisit_48hr;
