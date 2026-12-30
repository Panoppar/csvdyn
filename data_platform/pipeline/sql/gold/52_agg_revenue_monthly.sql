-- Revenue and patient count per month, OPD and IPD.
DROP TABLE IF EXISTS gold.agg_revenue_monthly;

CREATE TABLE gold.agg_revenue_monthly (
    `care_type` ENUM('OPD', 'IPD'),
    `report_month` DATE,
    `patient_count` INT,
    `total_revenue` DECIMAL(14,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.agg_revenue_monthly (`care_type`, `report_month`, `patient_count`, `total_revenue`)
SELECT `care_type`, `report_month`, SUM(`patient_count`), SUM(`total_revenue`)
FROM gold.fact_revenue_by_payor GROUP BY `care_type`, `report_month`;
