-- Mirror of 20_revenue_by_payor_opd.sql. Built and ingested every run
-- same as the OPD table, but intentionally has no Metabase cards yet --
-- Dashboard OPD's new "รายได้" tab covers OPD only (see README/commit
-- message); this table is here for a future IPD dashboard.
DROP TABLE IF EXISTS gold.revenue_by_payor_ipd;

CREATE TABLE gold.revenue_by_payor_ipd (
    `report_month` DATE,
    `payor_name` VARCHAR(255),
    `patient_count` INT,
    `total_revenue` DECIMAL(14,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.revenue_by_payor_ipd (`report_month`, `payor_name`, `patient_count`, `total_revenue`)
SELECT `report_month`, `payor_name`, `patient_count`, `total_revenue`
FROM silver.revenue_by_payor_ipd;
