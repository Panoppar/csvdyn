CREATE TABLE IF NOT EXISTS gold.discharge_outcome_summary (
    `medical_dc` VARCHAR(64) PRIMARY KEY,
    `discharge_count` INT,
    `pct_of_discharges` DECIMAL(5,2)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.discharge_outcome_summary;

INSERT INTO gold.discharge_outcome_summary (`medical_dc`, `discharge_count`, `pct_of_discharges`)
SELECT
    `medical_dc`,
    COUNT(*),
    ROUND(100.0 * COUNT(*) / (SELECT COUNT(*) FROM silver.discharged_patient_list), 2)
FROM silver.discharged_patient_list
WHERE `medical_dc` IS NOT NULL
GROUP BY `medical_dc`;
