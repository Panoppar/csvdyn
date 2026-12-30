-- One row per diagnosis event counted for disease surveillance: OPD visits and
-- IPD admissions with an ICD-10 code.
DROP TABLE IF EXISTS gold.fact_disease_event;

CREATE TABLE gold.fact_disease_event (
    `source` ENUM('OPD', 'IPD'),
    `visit_date` DATE,
    `icd10` VARCHAR(16),
    `fiscal_year` SMALLINT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.fact_disease_event (`source`, `visit_date`, `icd10`, `fiscal_year`)
SELECT 'OPD', `date`, `icd10`, `fiscal_year` FROM gold.fact_opd_visit WHERE `icd10` IS NOT NULL
UNION ALL
SELECT 'IPD', `date`, `icd10`, `fiscal_year` FROM gold.fact_ipd_admission WHERE `icd10` IS NOT NULL;
