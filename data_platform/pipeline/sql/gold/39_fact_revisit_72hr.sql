-- One row per OPD revisit within 72 hours.
DROP TABLE IF EXISTS gold.fact_revisit_72hr;

CREATE TABLE gold.fact_revisit_72hr (
    `no` INT,
    `revisit_vn` CHAR(64),
    `revisit_date` DATE,
    `last_visit_date` DATE,
    `last_discharge_date` DATE,
    `hn` CHAR(64),
    `revisit_department` VARCHAR(64),
    `age` VARCHAR(10),
    `ward` VARCHAR(64),
    `bed` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.fact_revisit_72hr (`no`, `revisit_vn`, `revisit_date`, `last_visit_date`, `last_discharge_date`, `hn`, `revisit_department`, `age`, `ward`, `bed`)
SELECT `no`, `revisit_vn`, `revisit_date`, `last_visit_date`, `last_discharge_date`, `hn`, `revisit_department`, `age`, `ward`, `bed`
FROM silver.revisit_72hr;
