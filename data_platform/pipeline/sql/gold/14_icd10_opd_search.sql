-- Patient-level ICD-10 search (matches the reference's "ค้นหาผู้ป่วยตามโรค"
-- page): built directly from silver.outpatientstatistics' per-visit
-- hn+icd10 rows, not from the pre-aggregated topdiagnosisreport, so it
-- can report true distinct-patient counts per code, not just visit
-- counts. `problem` (human-readable name) is filled in from
-- gold.opd_diagnosis_frequency where that code happens to also appear
-- in the hospital's own top-diagnosis report; codes outside that
-- report have no description available in de-identified data (the raw
-- Diagnosis text column is dropped by the outpatientstatistics rule --
-- see SECURITY.md) and are left NULL.
--
-- Depends on gold.opd_diagnosis_frequency already being rebuilt in this
-- same pass -- filename sorts after it (03_...) so that's guaranteed.
CREATE TABLE IF NOT EXISTS gold.icd10_opd_search (
    `icd10` VARCHAR(16) PRIMARY KEY,
    `problem` VARCHAR(255),
    `distinct_patients` INT,
    `visit_count` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.icd10_opd_search;

INSERT INTO gold.icd10_opd_search (`icd10`, `problem`, `distinct_patients`, `visit_count`)
SELECT s.`icd10`, d.`problem`, COUNT(DISTINCT s.`hn`), COUNT(*)
FROM silver.outpatientstatistics s
LEFT JOIN gold.opd_diagnosis_frequency d ON d.`code` = s.`icd10`
WHERE s.`icd10` IS NOT NULL
GROUP BY s.`icd10`, d.`problem`;
