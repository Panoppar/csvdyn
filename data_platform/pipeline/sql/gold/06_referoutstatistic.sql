CREATE TABLE IF NOT EXISTS gold.referoutstatistic (
    `no` INT,
    `visit_date` DATE,
    `hn` CHAR(64),
    `vn_an` CHAR(64),
    `refer_to` VARCHAR(255),
    `refer_from` VARCHAR(255),
    `refer_date` DATE,
    `refer_category` VARCHAR(32),
    `cause` VARCHAR(255)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.referoutstatistic;

INSERT INTO gold.referoutstatistic
    (`no`, `visit_date`, `hn`, `vn_an`, `refer_to`, `refer_from`, `refer_date`, `refer_category`, `cause`)
SELECT `no`, `visit_date`, `hn`, `vn_an`, `refer_to`, `refer_from`, `refer_date`, `refer_category`, `cause`
FROM silver.referoutstatistic;
