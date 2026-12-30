-- One row per appointment in the no-show export.
DROP TABLE IF EXISTS gold.fact_appointment_noshow;

CREATE TABLE gold.fact_appointment_noshow (
    `no` INT,
    `date` DATE,
    `time` TIME,
    `hn` CHAR(64),
    `gender` CHAR(1),
    `age` VARCHAR(10),
    `status` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.fact_appointment_noshow (`no`, `date`, `time`, `hn`, `gender`, `age`, `status`)
SELECT `no`, `date`, `time`, `hn`, `gender`, `age`, `status`
FROM silver.appointment_list_noshow;
