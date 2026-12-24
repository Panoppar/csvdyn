-- Mirror of 16_revenue_by_payor_opd.sql, see its comments.
DROP TABLE IF EXISTS silver.revenue_by_payor_ipd;

CREATE TABLE silver.revenue_by_payor_ipd (
    `report_month` DATE,
    `seq_no` INT,
    `payor_name` VARCHAR(255),
    `patient_count` INT,
    `total_revenue` DECIMAL(14,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO silver.revenue_by_payor_ipd
    (`report_month`, `seq_no`, `payor_name`, `patient_count`, `total_revenue`)
SELECT
    `_report_month`,
    CAST(`seq_no` AS UNSIGNED),
    NULLIF(`payor_name`, ''),
    CAST(`patient_count` AS UNSIGNED),
    CAST(`total_revenue` AS DECIMAL(14,2))
FROM bronze.revenuebypayoripd
WHERE `_report_month` IS NOT NULL;
