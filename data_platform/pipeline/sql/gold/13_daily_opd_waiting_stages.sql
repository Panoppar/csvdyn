-- Six-stage OPD waiting-time breakdown, matching a real hospital
-- dashboard's "OPD Waiting Time" report layout (reference screenshot,
-- not the reference's real data -- see data_platform/README.md).
-- Derived from the raw per-visit timestamps already in
-- silver.patient_waiting_time_statistics_op; stage boundaries are a
-- reasonable mapping onto that table's six recorded timestamps, not a
-- guaranteed match to how the reference hospital itself defines each
-- stage internally:
--   screening_wait      regis -> arrived
--   history_taking_wait arrived -> sent_to_doctor
--   doctor_wait          sent_to_doctor -> consult_start   (= existing wait_for_doctor)
--   consultation_min     consult_start -> consult_end
--   billing_wait         medical_discharge -> financial_discharge (= existing wait_for_billing_mins)
--   pharmacy_wait         financial_discharge -> medicine_dispense (= existing wait_for_pharmacy)
CREATE TABLE IF NOT EXISTS gold.daily_opd_waiting_stages (
    `visit_date` DATE PRIMARY KEY,
    `screening_wait_min` DECIMAL(6,1),
    `history_taking_wait_min` DECIMAL(6,1),
    `doctor_wait_min` DECIMAL(6,1),
    `consultation_min` DECIMAL(6,1),
    `billing_wait_min` DECIMAL(6,1),
    `pharmacy_wait_min` DECIMAL(6,1),
    `total_wait_min` DECIMAL(6,1)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.daily_opd_waiting_stages;

INSERT INTO gold.daily_opd_waiting_stages
    (`visit_date`, `screening_wait_min`, `history_taking_wait_min`, `doctor_wait_min`,
     `consultation_min`, `billing_wait_min`, `pharmacy_wait_min`, `total_wait_min`)
SELECT
    `visit_date`,
    AVG(TIMESTAMPDIFF(MINUTE, `regis`, `arrived`)),
    AVG(TIMESTAMPDIFF(MINUTE, `arrived`, `sent_to_doctor`)),
    AVG(`wait_for_doctor`),
    AVG(TIMESTAMPDIFF(MINUTE, `consult_start`, `consult_end`)),
    AVG(`wait_for_billing_mins`),
    AVG(`wait_for_pharmacy`),
    AVG(TIMESTAMPDIFF(MINUTE, `regis`, `medicine_dispense`))
FROM silver.patient_waiting_time_statistics_op
GROUP BY `visit_date`;
