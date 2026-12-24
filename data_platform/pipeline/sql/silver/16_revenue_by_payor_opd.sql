-- DROP + CREATE (not CREATE IF NOT EXISTS + TRUNCATE) so a schema
-- change here always takes effect on the next rebuild -- silver is a
-- full TRUNCATE+INSERT SELECT rebuild every run anyway, so dropping
-- the table loses nothing that INSERT SELECT doesn't immediately
-- restore from bronze.
--
-- revenuebypayoropd.csv has no date column of its own (it's a monthly
-- export, not a per-row log) -- report_month comes from bronze's
-- _report_month metadata column instead, filled in at upload time
-- (see rules.yaml's requires_report_month and upload-web/app.py).
DROP TABLE IF EXISTS silver.revenue_by_payor_opd;

CREATE TABLE silver.revenue_by_payor_opd (
    `report_month` DATE,
    `seq_no` INT,
    `payor_name` VARCHAR(255),
    `patient_count` INT,
    `total_revenue` DECIMAL(14,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO silver.revenue_by_payor_opd
    (`report_month`, `seq_no`, `payor_name`, `patient_count`, `total_revenue`)
SELECT
    `_report_month`,
    CAST(`seq_no` AS UNSIGNED),
    NULLIF(`payor_name`, ''),
    CAST(`patient_count` AS UNSIGNED),
    CAST(`total_revenue` AS DECIMAL(14,2))
FROM bronze.revenuebypayoropd
WHERE `_report_month` IS NOT NULL;
