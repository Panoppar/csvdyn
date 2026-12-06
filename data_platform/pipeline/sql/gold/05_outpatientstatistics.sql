-- Row-level, one row per OPD visit. `problem` is a per-row enrichment
-- join (not an aggregation) against the hospital's own pre-aggregated
-- topdiagnosisreport, which is the only place a human-readable
-- diagnosis label survives de-identification -- outpatientstatistics'
-- own Diagnosis text column is dropped by its csvdyn rule. Codes
-- outside that report have no description available and are left NULL.
-- DROP + CREATE (not CREATE IF NOT EXISTS + TRUNCATE) so a schema
-- change here always takes effect on the next rebuild -- gold is a
-- full TRUNCATE+INSERT SELECT rebuild every run anyway (see README),
-- so dropping the table loses nothing that INSERT SELECT doesn't
-- immediately restore from silver.
DROP TABLE IF EXISTS gold.outpatientstatistics;

CREATE TABLE gold.outpatientstatistics (
    `no` INT,
    `date` DATE,
    `hn` CHAR(64),
    `vn` CHAR(64),
    `age` VARCHAR(10),
    `icd10` VARCHAR(16),
    `problem` VARCHAR(255),
    `payor` VARCHAR(64),
    `dc_date` DATE,
    -- Thai fiscal year (พ.ศ.) the visit falls in: Oct-Dec belongs to the
    -- NEXT Buddhist year (e.g. Oct 2024 -> 2568), Jan-Sep to the current
    -- one (e.g. Sep 2025 -> 2568) -- i.e. FY2568 runs 1 Oct 2567-1 Oct
    -- 2568 (Gregorian: 1 Oct 2024 through 30 Sep 2025).
    `fiscal_year` SMALLINT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.outpatientstatistics (`no`, `date`, `hn`, `vn`, `age`, `icd10`, `problem`, `payor`, `dc_date`, `fiscal_year`)
SELECT o.`no`, o.`date`, o.`hn`, o.`vn`, o.`age`, o.`icd10`, d.`problem`, o.`payor`, o.`dc_date`,
    CASE WHEN MONTH(o.`date`) >= 10 THEN YEAR(o.`date`) + 544 ELSE YEAR(o.`date`) + 543 END
FROM silver.outpatientstatistics o
LEFT JOIN silver.topdiagnosisreport d ON d.`code` = o.`icd10`;
