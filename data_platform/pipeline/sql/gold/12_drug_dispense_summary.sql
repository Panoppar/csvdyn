-- No date or patient column exists anywhere in drugdispense_by_benefits
-- (by the original file's own schema -- see config/rules.yaml), so this
-- is a pure drug-level ledger summary, not a time series.
CREATE TABLE IF NOT EXISTS gold.drug_dispense_summary (
    `drug_name` VARCHAR(255) PRIMARY KEY,
    `total_quantity` INT,
    `total_value` DECIMAL(14,2),
    `total_cost` DECIMAL(14,2),
    `dispense_line_count` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.drug_dispense_summary;

INSERT INTO gold.drug_dispense_summary (`drug_name`, `total_quantity`, `total_value`, `total_cost`, `dispense_line_count`)
SELECT `drug_name`, SUM(`quantity`), SUM(`value`), SUM(`cost`), COUNT(*)
FROM silver.drugdispense_by_benefits
WHERE `drug_name` IS NOT NULL
GROUP BY `drug_name`;
