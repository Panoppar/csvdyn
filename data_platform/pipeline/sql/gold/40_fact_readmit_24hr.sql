-- One row per readmission within 24 hours.
DROP TABLE IF EXISTS gold.fact_readmit_24hr;

CREATE TABLE gold.fact_readmit_24hr (
    `no` INT,
    `last_visit_date` DATE,
    `last_discharge_date` DATE,
    `hn` CHAR(64),
    `vn` CHAR(64),
    `age` VARCHAR(10),
    `ward` VARCHAR(64),
    `bed` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.fact_readmit_24hr (`no`, `last_visit_date`, `last_discharge_date`, `hn`, `vn`, `age`, `ward`, `bed`)
SELECT `no`, `last_visit_date`, `last_discharge_date`, `hn`, `vn`, `age`, `ward`, `bed`
FROM silver.readmit_24hr;
