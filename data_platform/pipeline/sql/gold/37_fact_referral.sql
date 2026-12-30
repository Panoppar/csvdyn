-- One row per referral out.
DROP TABLE IF EXISTS gold.fact_referral;

CREATE TABLE gold.fact_referral (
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

INSERT INTO gold.fact_referral (`no`, `visit_date`, `hn`, `vn_an`, `refer_to`, `refer_from`, `refer_date`, `refer_category`, `cause`)
SELECT `no`, `visit_date`, `hn`, `vn_an`, `refer_to`, `refer_from`, `refer_date`, `refer_category`, `cause`
FROM silver.referoutstatistic;
