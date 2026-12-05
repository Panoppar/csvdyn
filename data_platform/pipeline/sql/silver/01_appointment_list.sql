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

-- Unlike every other rule, appointment_list's own csvdyn rule reformats
-- "date" to ISO (%Y-%m-%d) during the local transform (action:
-- format_date) -- every other rule's date-shaped columns are kept
-- as-is from the source file (dd/mm/yyyy in our mock data), but this
-- one is already ISO by the time it reaches bronze.
INSERT INTO silver.appointment_list (`no`, `date`, `time`, `hn`, `gender`, `age`, `status`)
SELECT
    CAST(`no` AS UNSIGNED),
    STR_TO_DATE(`date`, '%Y-%m-%d'),
    STR_TO_DATE(`time`, '%H:%i'),
    NULLIF(`hn`, ''),
    NULLIF(`gender`, ''),
    NULLIF(`age`, ''),
    NULLIF(`status`, '')
FROM bronze.appointment_list;
