-- Inpatient census per day, limited to the days the loaded data covers. A stay
-- occupies a bed if admitted on or before the day and not yet discharged by it.
DROP TABLE IF EXISTS gold.agg_ipd_census_daily;

CREATE TABLE gold.agg_ipd_census_daily (
    `date` DATE PRIMARY KEY,
    `fiscal_year` SMALLINT,
    `occupied_beds` INT,
    `admissions` INT,
    `discharges` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.agg_ipd_census_daily (`date`, `fiscal_year`, `occupied_beds`, `admissions`, `discharges`)
SELECT c.`date`, c.`fiscal_year`,
    (SELECT COUNT(*) FROM gold.fact_ipd_admission w
      LEFT JOIN gold.fact_ipd_discharge x ON x.an = w.an
      WHERE w.`date` <= c.`date` AND (x.discharged_date IS NULL OR x.discharged_date > c.`date`)),
    (SELECT COUNT(*) FROM gold.fact_ipd_admission w
      LEFT JOIN gold.fact_ipd_discharge x ON x.an = w.an
      WHERE w.`date` = c.`date`),
    (SELECT COUNT(*) FROM gold.fact_ipd_discharge x WHERE x.discharged_date = c.`date`)
FROM gold.dim_date c
WHERE c.`date` >= (SELECT MIN(`date`) FROM gold.fact_ipd_admission)
  AND c.`date` <= (SELECT GREATEST(MAX(admitted_date), MAX(discharged_date)) FROM gold.fact_ipd_discharge);
