-- DROP + CREATE (not CREATE IF NOT EXISTS + TRUNCATE) so a schema
-- change here always takes effect on the next rebuild -- gold is a
-- full TRUNCATE+INSERT SELECT rebuild every run anyway (see README),
-- so dropping the table loses nothing that INSERT SELECT doesn't
-- immediately restore from silver.
DROP TABLE IF EXISTS gold.revenue_by_payor_opd;

CREATE TABLE gold.revenue_by_payor_opd (
    `report_month` DATE,
    `payor_name` VARCHAR(255),
    `patient_count` INT,
    `total_revenue` DECIMAL(14,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.revenue_by_payor_opd (`report_month`, `payor_name`, `patient_count`, `total_revenue`)
SELECT `report_month`, `payor_name`, `patient_count`, `total_revenue`
FROM silver.revenue_by_payor_opd;
