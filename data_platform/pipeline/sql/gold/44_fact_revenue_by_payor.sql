-- Monthly revenue snapshot by payor, OPD and IPD in one fact (care_type).
DROP TABLE IF EXISTS gold.fact_revenue_by_payor;

CREATE TABLE gold.fact_revenue_by_payor (
    `care_type` ENUM('OPD', 'IPD'),
    `report_month` DATE,
    `payor_name` VARCHAR(255),
    `patient_count` INT,
    `total_revenue` DECIMAL(14,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.fact_revenue_by_payor (`care_type`, `report_month`, `payor_name`, `patient_count`, `total_revenue`)
SELECT 'OPD', `report_month`, `payor_name`, `patient_count`, `total_revenue` FROM silver.revenue_by_payor_opd
UNION ALL
SELECT 'IPD', `report_month`, `payor_name`, `patient_count`, `total_revenue` FROM silver.revenue_by_payor_ipd;
