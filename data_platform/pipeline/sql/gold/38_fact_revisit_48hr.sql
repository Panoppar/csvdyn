-- One row per OPD revisit within 48 hours.
DROP TABLE IF EXISTS gold.fact_revisit_48hr;

CREATE TABLE gold.fact_revisit_48hr (
    `no` INT,
    `last_visit_date` DATE,
    `last_discharge_date` DATE,
    `hn` CHAR(64),
    `vn` CHAR(64),
    `age` VARCHAR(10),
    `current_diag` VARCHAR(255),
    `last_diag` VARCHAR(255)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.fact_revisit_48hr (`no`, `last_visit_date`, `last_discharge_date`, `hn`, `vn`, `age`, `current_diag`, `last_diag`)
SELECT `no`, `last_visit_date`, `last_discharge_date`, `hn`, `vn`, `age`, `current_diag`, `last_diag`
FROM silver.revisit_48hr;
