CREATE TABLE IF NOT EXISTS silver.appointment_not_arrive (
    `no` INT,
    `appointment_date` DATE,
    `hn` CHAR(64),
    `status` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.appointment_not_arrive;

INSERT INTO silver.appointment_not_arrive (`no`, `appointment_date`, `hn`, `status`)
SELECT
    CAST(`no` AS UNSIGNED),
    STR_TO_DATE(`appointment_date`, '%d/%m/%Y'),
    NULLIF(`hn`, ''),
    NULLIF(`status`, '')
FROM bronze.appointment_not_arrive;
