-- Row-level, one row per diagnosis event eligible for 506/13-dangerous-
-- disease surveillance: every OPD visit (gold.outpatientstatistics) and
-- every IPD admission (gold.patient_on_wards) with a non-null ICD-10,
-- unioned together (`source` says which). Kept row-level, with map
-- joins and epi-week/period aggregation done in Metabase SQL at query
-- time, same as every other gold.*.sql -- this table is not pre-
-- aggregated by 506 code or dangerous-disease.
--
-- DROP + CREATE (not CREATE IF NOT EXISTS + TRUNCATE): see
-- gold.outpatientstatistics for why.
DROP TABLE IF EXISTS gold.disease_surveillance_events;

CREATE TABLE gold.disease_surveillance_events (
    `source` ENUM('OPD', 'IPD'),
    `visit_date` DATE,
    `icd10` VARCHAR(16),
    -- See gold.outpatientstatistics.fiscal_year for the Buddhist-year
    -- fiscal-year convention (Oct-Dec -> next พ.ศ., Jan-Sep -> same พ.ศ.).
    `fiscal_year` SMALLINT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.disease_surveillance_events (`source`, `visit_date`, `icd10`, `fiscal_year`)
SELECT 'OPD', o.`date`, o.`icd10`, o.`fiscal_year`
FROM gold.outpatientstatistics o
WHERE o.`icd10` IS NOT NULL
UNION ALL
SELECT 'IPD', p.`date`, p.`icd10`, p.`fiscal_year`
FROM gold.patient_on_wards p
WHERE p.`icd10` IS NOT NULL;
