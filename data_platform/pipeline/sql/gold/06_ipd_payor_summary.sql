CREATE TABLE IF NOT EXISTS gold.ipd_payor_summary (
    `payor` VARCHAR(32) PRIMARY KEY,
    `admission_count` INT,
    `avg_los_days` DECIMAL(6,1),
    `total_charges` DECIMAL(14,2),
    `total_outstanding_balance` DECIMAL(14,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.ipd_payor_summary;

INSERT INTO gold.ipd_payor_summary
    (`payor`, `admission_count`, `avg_los_days`, `total_charges`, `total_outstanding_balance`)
SELECT `payor`, COUNT(*), AVG(`los`), SUM(`total`), SUM(`balance`)
FROM silver.patient_on_wards
WHERE `payor` IS NOT NULL
GROUP BY `payor`;
