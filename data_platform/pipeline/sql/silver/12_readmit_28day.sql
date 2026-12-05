CREATE TABLE IF NOT EXISTS silver.readmit_28day (
    `no` INT,
    `last_visit_date` DATE,
    `last_discharge_date` DATE,
    `current_visit_date` DATE,
    `hn` CHAR(64),
    `an` CHAR(64),
    `age` VARCHAR(10),
    `diagnosis` VARCHAR(255)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.readmit_28day;

INSERT INTO silver.readmit_28day
    (`no`, `last_visit_date`, `last_discharge_date`, `current_visit_date`, `hn`, `an`, `age`, `diagnosis`)
SELECT
    CAST(`no` AS UNSIGNED),
    STR_TO_DATE(`last_visit_date`, '%d/%m/%Y'),
    STR_TO_DATE(`last_discharge_date`, '%d/%m/%Y'),
    STR_TO_DATE(`current_visit_date`, '%d/%m/%Y'),
    NULLIF(`hn`, ''),
    NULLIF(`an`, ''),
    NULLIF(`age`, ''),
    NULLIF(`diagnosis`, '')
FROM bronze.readmit_28day;
