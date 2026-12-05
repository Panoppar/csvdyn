-- Grouped by the PRIOR discharge's month (last_discharge_date): like
-- revisit_summary, readmit24hr.csv's own schema has no explicit new-
-- admission date column (only a hashed VN), so last_discharge_date is
-- the one date field common to both the 24hr and 28day report shapes.
CREATE TABLE IF NOT EXISTS gold.readmit_summary (
    `month` CHAR(7),
    `readmit_kind` VARCHAR(8),
    `readmit_count` INT,
    PRIMARY KEY (`month`, `readmit_kind`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.readmit_summary;

INSERT INTO gold.readmit_summary (`month`, `readmit_kind`, `readmit_count`)
SELECT DATE_FORMAT(`last_discharge_date`, '%Y-%m'), '24hr', COUNT(*)
FROM silver.readmit_24hr
WHERE `last_discharge_date` IS NOT NULL
GROUP BY DATE_FORMAT(`last_discharge_date`, '%Y-%m')
UNION ALL
SELECT DATE_FORMAT(`last_discharge_date`, '%Y-%m'), '28day', COUNT(*)
FROM silver.readmit_28day
WHERE `last_discharge_date` IS NOT NULL
GROUP BY DATE_FORMAT(`last_discharge_date`, '%Y-%m');
