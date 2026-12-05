CREATE TABLE IF NOT EXISTS gold.readmit_24hr (
    `no` INT,
    `last_visit_date` DATE,
    `last_discharge_date` DATE,
    `hn` CHAR(64),
    `vn` CHAR(64),
    `age` VARCHAR(10),
    `ward` VARCHAR(64),
    `bed` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.readmit_24hr;

INSERT INTO gold.readmit_24hr (`no`, `last_visit_date`, `last_discharge_date`, `hn`, `vn`, `age`, `ward`, `bed`)
SELECT `no`, `last_visit_date`, `last_discharge_date`, `hn`, `vn`, `age`, `ward`, `bed`
FROM silver.readmit_24hr;
