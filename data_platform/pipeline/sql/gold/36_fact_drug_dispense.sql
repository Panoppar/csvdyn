-- One row per drug dispense line.
DROP TABLE IF EXISTS gold.fact_drug_dispense;

CREATE TABLE gold.fact_drug_dispense (
    `drug_name` VARCHAR(255),
    `drug_code` VARCHAR(32),
    `quantity` INT,
    `unit` VARCHAR(32),
    `value` DECIMAL(12,2),
    `cost` DECIMAL(12,2),
    `service_point` VARCHAR(64),
    `payor_plan` VARCHAR(64),
    `agreement_plan` VARCHAR(64)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.fact_drug_dispense (`drug_name`, `drug_code`, `quantity`, `unit`, `value`, `cost`, `service_point`, `payor_plan`, `agreement_plan`)
SELECT `drug_name`, `drug_code`, `quantity`, `unit`, `value`, `cost`, `service_point`, `payor_plan`, `agreement_plan`
FROM silver.drugdispense_by_benefits;
