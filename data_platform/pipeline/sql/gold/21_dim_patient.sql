-- Patient dimension, keyed by the hashed HN. sex comes from the discharge list
-- (the OPD export has none). first_opd_visit_date is the first visit in the data.
DROP TABLE IF EXISTS gold.dim_patient;

CREATE TABLE gold.dim_patient (
    `hn` CHAR(64) PRIMARY KEY,
    `sex` CHAR(1),
    `first_opd_visit_date` DATE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO gold.dim_patient (`hn`, `sex`, `first_opd_visit_date`)
SELECT h.hn, s.sex, f.first_date
FROM (
    SELECT `hn` FROM silver.outpatientstatistics WHERE `hn` IS NOT NULL
    UNION SELECT `hn` FROM silver.patient_on_wards WHERE `hn` IS NOT NULL
    UNION SELECT `hn` FROM silver.discharged_patient_list WHERE `hn` IS NOT NULL
) h
LEFT JOIN (SELECT `hn`, MAX(`sex`) AS sex FROM silver.discharged_patient_list GROUP BY `hn`) s ON s.`hn` = h.hn
LEFT JOIN (SELECT `hn`, MIN(`date`) AS first_date FROM silver.outpatientstatistics GROUP BY `hn`) f ON f.`hn` = h.hn;
