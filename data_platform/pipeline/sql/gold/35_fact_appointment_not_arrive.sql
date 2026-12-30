-- One row per appointment in the not-arrived export.
DROP TABLE IF EXISTS gold.fact_appointment_not_arrive;

CREATE TABLE gold.fact_appointment_not_arrive (
    `no` INT,
    `appointment_date` DATE,
    `hn` CHAR(64),
    `status` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.fact_appointment_not_arrive (`no`, `appointment_date`, `hn`, `status`)
SELECT `no`, `appointment_date`, `hn`, `status`
FROM silver.appointment_not_arrive;
