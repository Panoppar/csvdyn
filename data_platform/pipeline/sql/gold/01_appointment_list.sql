-- Gold is now a row-level, as-is copy of silver (no GROUP BY/aggregation
-- anywhere in this layer) -- aggregation happens in each Metabase
-- question's own SQL instead, not pre-baked into gold. See
-- data_platform/README.md for why, and for the privacy consequence:
-- gold now carries hashed HN/VN/AN at row granularity, same as silver.
CREATE TABLE IF NOT EXISTS gold.appointment_list (
    `no` INT,
    `date` DATE,
    `time` TIME,
    `hn` CHAR(64),
    `gender` CHAR(1),
    `age` VARCHAR(10),
    `status` VARCHAR(32)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.appointment_list;

INSERT INTO gold.appointment_list (`no`, `date`, `time`, `hn`, `gender`, `age`, `status`)
SELECT `no`, `date`, `time`, `hn`, `gender`, `age`, `status`
FROM silver.appointment_list;
