-- Daily OPD volume + average patient-flow timing. Volume and timing are
-- aggregated SEPARATELY (by date, not by patient) and then joined on
-- date -- the two source tables don't share a visit-level key (only
-- outpatientstatistics has a VN; patientwaitingtimestatisticsop only
-- has HN + visit date), so joining at patient-visit granularity could
-- double-count a patient with two visits on the same day. Joining
-- pre-aggregated daily totals avoids that entirely.
CREATE TABLE IF NOT EXISTS gold.daily_opd_summary (
    `visit_date` DATE PRIMARY KEY,
    `visit_count` INT,
    `avg_wait_for_doctor_min` DECIMAL(6,1),
    `avg_wait_for_billing_min` DECIMAL(6,1),
    `avg_wait_for_pharmacy_min` DECIMAL(6,1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.daily_opd_summary;

INSERT INTO gold.daily_opd_summary
    (`visit_date`, `visit_count`, `avg_wait_for_doctor_min`, `avg_wait_for_billing_min`, `avg_wait_for_pharmacy_min`)
SELECT
    v.`date`,
    v.visit_count,
    w.avg_wait_for_doctor,
    w.avg_wait_for_billing,
    w.avg_wait_for_pharmacy
FROM (
    SELECT `date`, COUNT(*) AS visit_count
    FROM silver.outpatientstatistics
    GROUP BY `date`
) v
LEFT JOIN (
    SELECT `visit_date`,
           AVG(`wait_for_doctor`) AS avg_wait_for_doctor,
           AVG(`wait_for_billing_mins`) AS avg_wait_for_billing,
           AVG(`wait_for_pharmacy`) AS avg_wait_for_pharmacy
    FROM silver.patient_waiting_time_statistics_op
    GROUP BY `visit_date`
) w ON w.visit_date = v.`date`;
