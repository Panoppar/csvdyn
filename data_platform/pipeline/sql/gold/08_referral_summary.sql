CREATE TABLE IF NOT EXISTS gold.referral_summary (
    `month` CHAR(7),
    `refer_category` VARCHAR(32),
    `referral_count` INT,
    PRIMARY KEY (`month`, `refer_category`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.referral_summary;

INSERT INTO gold.referral_summary (`month`, `refer_category`, `referral_count`)
SELECT DATE_FORMAT(`visit_date`, '%Y-%m'), `refer_category`, COUNT(*)
FROM silver.referoutstatistic
WHERE `refer_category` IS NOT NULL
GROUP BY DATE_FORMAT(`visit_date`, '%Y-%m'), `refer_category`;
