-- DROP + CREATE (not CREATE IF NOT EXISTS + TRUNCATE) so a schema
-- change here always takes effect on the next rebuild -- silver is a
-- full TRUNCATE+INSERT SELECT rebuild every run anyway, so dropping
-- the table loses nothing that INSERT SELECT doesn't immediately
-- restore from bronze.
DROP TABLE IF EXISTS silver.drugdispense_by_benefits;

CREATE TABLE silver.drugdispense_by_benefits (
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

INSERT INTO silver.drugdispense_by_benefits
    (`drug_name`, `drug_code`, `quantity`, `unit`, `value`, `cost`, `service_point`, `payor_plan`, `agreement_plan`)
SELECT
    NULLIF(`drug_name`, ''),
    NULLIF(`drug_code`, ''),
    CAST(`quantity` AS UNSIGNED),
    NULLIF(`unit`, ''),
    CAST(`value` AS DECIMAL(12,2)),
    CAST(`cost` AS DECIMAL(12,2)),
    NULLIF(`service_point`, ''),
    NULLIF(`payor_plan`, ''),
    NULLIF(`agreement_plan`, '')
FROM bronze.drugdispense_by_benefits;
