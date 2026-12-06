-- Row-level, one row per admission. `problem` is a per-row enrichment
-- join against the hospital's own pre-aggregated top10diagnosisrforipd
-- report -- patient_on_wards' own Diagnosis text is dropped by its
-- csvdyn rule, so only codes IN that top-10 list get a label here;
-- everything else is NULL (a real limitation, not a bug).
-- DROP + CREATE (not CREATE IF NOT EXISTS + TRUNCATE) so a schema
-- change here always takes effect on the next rebuild -- gold is a
-- full TRUNCATE+INSERT SELECT rebuild every run anyway (see README),
-- so dropping the table loses nothing that INSERT SELECT doesn't
-- immediately restore from silver.
DROP TABLE IF EXISTS gold.patient_on_wards;

CREATE TABLE gold.patient_on_wards (
    `no` INT,
    `date` DATE,
    `hn` CHAR(64),
    `an` CHAR(64),
    `age` VARCHAR(10),
    `icd10` VARCHAR(16),
    `problem` VARCHAR(255),
    `payor` VARCHAR(64),
    `nationality` VARCHAR(32),
    `bed` VARCHAR(32),
    `los` INT,
    `total` DECIMAL(12,2),
    `deposit` DECIMAL(12,2),
    `balance` DECIMAL(12,2),
    -- See gold.outpatientstatistics.fiscal_year for the Buddhist-year
    -- fiscal-year convention (Oct-Dec -> next พ.ศ., Jan-Sep -> same พ.ศ.).
    `fiscal_year` SMALLINT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.patient_on_wards
    (`no`, `date`, `hn`, `an`, `age`, `icd10`, `problem`, `payor`, `nationality`, `bed`, `los`, `total`, `deposit`, `balance`, `fiscal_year`)
SELECT p.`no`, p.`date`, p.`hn`, p.`an`, p.`age`, p.`icd10`, d.`problem`, p.`payor`, p.`nationality`, p.`bed`,
       p.`los`, p.`total`, p.`deposit`, p.`balance`,
       CASE WHEN MONTH(p.`date`) >= 10 THEN YEAR(p.`date`) + 544 ELSE YEAR(p.`date`) + 543 END
FROM silver.patient_on_wards p
LEFT JOIN silver.top10_diagnosis_ipd d ON d.`code` = p.`icd10`;
