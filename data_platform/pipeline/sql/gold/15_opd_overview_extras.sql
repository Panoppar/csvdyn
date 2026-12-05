-- Small supporting gold tables for the Home Overview dashboard, so that
-- Metabase (whose DB user only has SELECT on gold -- see
-- mysql/init/02_users.sh) never needs direct access to silver, which
-- still carries hashed-but-sensitive identifiers (see SECURITY.md A4).
-- Anything Metabase needs from a silver table gets pre-aggregated here
-- by the pipeline service, which does have cross-schema access.
CREATE TABLE IF NOT EXISTS gold.opd_visits_by_hour (
    `hour_of_day` TINYINT PRIMARY KEY,
    `visit_count` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.opd_visits_by_hour;

INSERT INTO gold.opd_visits_by_hour (`hour_of_day`, `visit_count`)
SELECT HOUR(`arrived`), COUNT(*)
FROM silver.patient_waiting_time_statistics_op
WHERE `arrived` IS NOT NULL
GROUP BY HOUR(`arrived`);

CREATE TABLE IF NOT EXISTS gold.opd_payor_mix (
    `payor` VARCHAR(32) PRIMARY KEY,
    `visit_count` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.opd_payor_mix;

INSERT INTO gold.opd_payor_mix (`payor`, `visit_count`)
SELECT `payor`, COUNT(*)
FROM silver.outpatientstatistics
WHERE `payor` IS NOT NULL
GROUP BY `payor`;

CREATE TABLE IF NOT EXISTS gold.opd_patient_summary (
    `distinct_patients` INT,
    `total_visits` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.opd_patient_summary;

INSERT INTO gold.opd_patient_summary (`distinct_patients`, `total_visits`)
SELECT COUNT(DISTINCT `hn`), COUNT(*)
FROM silver.outpatientstatistics
WHERE `icd10` IS NOT NULL;
