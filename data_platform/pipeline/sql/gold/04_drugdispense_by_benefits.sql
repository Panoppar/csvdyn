CREATE TABLE IF NOT EXISTS gold.drugdispense_by_benefits (
    `drug_name` VARCHAR(255),
    `drug_code` VARCHAR(32),
    `quantity` INT,
    `unit` VARCHAR(32),
    `value` DECIMAL(12,2),
    `cost` DECIMAL(12,2),
    `service_point` VARCHAR(64),
    `payor_plan` VARCHAR(32),
    `agreement_plan` VARCHAR(64)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.drugdispense_by_benefits;

INSERT INTO gold.drugdispense_by_benefits
    (`drug_name`, `drug_code`, `quantity`, `unit`, `value`, `cost`, `service_point`, `payor_plan`, `agreement_plan`)
SELECT `drug_name`, `drug_code`, `quantity`, `unit`, `value`, `cost`, `service_point`, `payor_plan`, `agreement_plan`
FROM silver.drugdispense_by_benefits;
