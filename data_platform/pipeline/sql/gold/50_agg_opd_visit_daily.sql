-- OPD visits per day.
DROP TABLE IF EXISTS gold.agg_opd_visit_daily;

CREATE TABLE gold.agg_opd_visit_daily (
    `date` DATE,
    `fiscal_year` SMALLINT,
    `visit_count` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.agg_opd_visit_daily (`date`, `fiscal_year`, `visit_count`)
SELECT `date`, `fiscal_year`, COUNT(*) FROM gold.fact_opd_visit GROUP BY `date`, `fiscal_year`;
