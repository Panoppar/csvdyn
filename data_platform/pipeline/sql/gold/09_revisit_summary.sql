-- Grouped by the ORIGINAL visit's month (last_visit_date), not the
-- revisit's own month: Revisit48Hr.csv's own schema has no explicit
-- revisit-date column (only the hashed VN of the new visit, which
-- can't be decoded back into a date), so last_visit_date is the only
-- date common to both the 48hr and 72hr report shapes.
CREATE TABLE IF NOT EXISTS gold.revisit_summary (
    `month` CHAR(7),
    `revisit_kind` VARCHAR(8),
    `revisit_count` INT,
    PRIMARY KEY (`month`, `revisit_kind`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.revisit_summary;

INSERT INTO gold.revisit_summary (`month`, `revisit_kind`, `revisit_count`)
SELECT DATE_FORMAT(`last_visit_date`, '%Y-%m'), '48hr', COUNT(*)
FROM silver.revisit_48hr
WHERE `last_visit_date` IS NOT NULL
GROUP BY DATE_FORMAT(`last_visit_date`, '%Y-%m')
UNION ALL
SELECT DATE_FORMAT(`last_visit_date`, '%Y-%m'), '72hr', COUNT(*)
FROM silver.revisit_72hr
WHERE `last_visit_date` IS NOT NULL
GROUP BY DATE_FORMAT(`last_visit_date`, '%Y-%m');
