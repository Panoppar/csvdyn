-- Row-level, one row per OPD visit, with three additional PER-ROW
-- derived columns (screening/history-taking/consultation durations --
-- plain TIMESTAMPDIFF, not an aggregate) alongside the three wait
-- stages already computed per-row back in the source mock data
-- (wait_for_doctor, wait_for_billing_mins, wait_for_pharmacy). No row
-- is collapsed into another here; averaging across visits is a question
-- for whatever Metabase chart reads this table, not for gold itself.
CREATE TABLE IF NOT EXISTS gold.patient_waiting_time_statistics_op (
    `no` INT,
    `visit_date` DATE,
    `hn` CHAR(64),
    `regis` TIME,
    `arrived` TIME,
    `sent_to_doctor` TIME,
    `consult_start` TIME,
    `consult_end` TIME,
    `medical_discharge` TIME,
    `financial_discharge` TIME,
    `medicine_dispense` TIME,
    `screening_wait_min` INT,
    `history_taking_wait_min` INT,
    `doctor_wait_min` INT,
    `consultation_min` INT,
    `billing_wait_min` INT,
    `pharmacy_wait_min` INT,
    `total_wait_min` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.patient_waiting_time_statistics_op;

INSERT INTO gold.patient_waiting_time_statistics_op
    (`no`, `visit_date`, `hn`, `regis`, `arrived`, `sent_to_doctor`, `consult_start`, `consult_end`,
     `medical_discharge`, `financial_discharge`, `medicine_dispense`,
     `screening_wait_min`, `history_taking_wait_min`, `doctor_wait_min`,
     `consultation_min`, `billing_wait_min`, `pharmacy_wait_min`, `total_wait_min`)
SELECT
    `no`, `visit_date`, `hn`, `regis`, `arrived`, `sent_to_doctor`, `consult_start`, `consult_end`,
    `medical_discharge`, `financial_discharge`, `medicine_dispense`,
    TIMESTAMPDIFF(MINUTE, `regis`, `arrived`),
    TIMESTAMPDIFF(MINUTE, `arrived`, `sent_to_doctor`),
    `wait_for_doctor`,
    TIMESTAMPDIFF(MINUTE, `consult_start`, `consult_end`),
    `wait_for_billing_mins`,
    `wait_for_pharmacy`,
    TIMESTAMPDIFF(MINUTE, `regis`, `medicine_dispense`)
FROM silver.patient_waiting_time_statistics_op;
