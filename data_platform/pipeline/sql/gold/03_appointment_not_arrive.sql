CREATE TABLE IF NOT EXISTS gold.appointment_not_arrive (
    `no` INT,
    `appointment_date` DATE,
    `hn` CHAR(64),
    `status` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.appointment_not_arrive;

INSERT INTO gold.appointment_not_arrive (`no`, `appointment_date`, `hn`, `status`)
SELECT `no`, `appointment_date`, `hn`, `status`
FROM silver.appointment_not_arrive;
