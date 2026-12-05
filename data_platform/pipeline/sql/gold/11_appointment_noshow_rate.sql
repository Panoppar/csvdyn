CREATE TABLE IF NOT EXISTS gold.appointment_noshow_rate (
    `month` CHAR(7) PRIMARY KEY,
    `total_appointments` INT,
    `noshow_count` INT,
    `noshow_rate_pct` DECIMAL(5,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.appointment_noshow_rate;

INSERT INTO gold.appointment_noshow_rate (`month`, `total_appointments`, `noshow_count`, `noshow_rate_pct`)
SELECT
    DATE_FORMAT(`date`, '%Y-%m'),
    COUNT(*),
    SUM(CASE WHEN `status` = 'no-show' THEN 1 ELSE 0 END),
    ROUND(100.0 * SUM(CASE WHEN `status` = 'no-show' THEN 1 ELSE 0 END) / COUNT(*), 2)
FROM silver.appointment_list
GROUP BY DATE_FORMAT(`date`, '%Y-%m');
