CREATE TABLE IF NOT EXISTS silver.appointment_list (
    `no` INT,
    `date` DATE,
    `time` TIME,
    `hn` CHAR(64),
    `gender` CHAR(1),
    `age` VARCHAR(10),
    `status` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.appointment_list;

INSERT INTO silver.appointment_list (`no`, `date`, `time`, `hn`, `gender`, `age`, `status`)
SELECT
    CAST(`no` AS UNSIGNED),
    STR_TO_DATE(`date`, '%d/%m/%Y'),
    STR_TO_DATE(`time`, '%H:%i'),
    NULLIF(`hn`, ''),
    NULLIF(`gender`, ''),
    NULLIF(`age`, ''),
    NULLIF(`status`, '')
FROM bronze.appointment_list;
