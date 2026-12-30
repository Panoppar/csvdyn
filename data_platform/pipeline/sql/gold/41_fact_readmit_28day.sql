-- One row per readmission within 28 days.
DROP TABLE IF EXISTS gold.fact_readmit_28day;

CREATE TABLE gold.fact_readmit_28day (
    `no` INT,
    `last_visit_date` DATE,
    `last_discharge_date` DATE,
    `current_visit_date` DATE,
    `hn` CHAR(64),
    `an` CHAR(64),
    `age` VARCHAR(10),
    `diagnosis` VARCHAR(255)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.fact_readmit_28day (`no`, `last_visit_date`, `last_discharge_date`, `current_visit_date`, `hn`, `an`, `age`, `diagnosis`)
SELECT `no`, `last_visit_date`, `last_discharge_date`, `current_visit_date`, `hn`, `an`, `age`, `diagnosis`
FROM silver.readmit_28day;
