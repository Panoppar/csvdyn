CREATE TABLE IF NOT EXISTS gold.ipd_daily_census (
    `admit_date` DATE PRIMARY KEY,
    `admission_count` INT,
    `avg_los_days` DECIMAL(6,1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.ipd_daily_census;

INSERT INTO gold.ipd_daily_census (`admit_date`, `admission_count`, `avg_los_days`)
SELECT `date`, COUNT(*), AVG(`los`)
FROM silver.patient_on_wards
GROUP BY `date`;
