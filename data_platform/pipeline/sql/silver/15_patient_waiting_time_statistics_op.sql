CREATE TABLE IF NOT EXISTS silver.patient_waiting_time_statistics_op (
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
    `wait_for_doctor` INT,
    `wait_for_billing_mins` INT,
    `wait_for_pharmacy` INT
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE silver.patient_waiting_time_statistics_op;

INSERT INTO silver.patient_waiting_time_statistics_op
    (`no`, `visit_date`, `hn`, `regis`, `arrived`, `sent_to_doctor`, `consult_start`, `consult_end`,
     `medical_discharge`, `financial_discharge`, `medicine_dispense`, `wait_for_doctor`, `wait_for_billing_mins`, `wait_for_pharmacy`)
SELECT
    CAST(`no` AS UNSIGNED),
    STR_TO_DATE(`visit_date`, '%d/%m/%Y'),
    NULLIF(`hn`, ''),
    STR_TO_DATE(`regis`, '%H:%i'),
    STR_TO_DATE(`arrived`, '%H:%i'),
    STR_TO_DATE(`sent_to_doctor`, '%H:%i'),
    STR_TO_DATE(`consult_start`, '%H:%i'),
    STR_TO_DATE(`consult_end`, '%H:%i'),
    STR_TO_DATE(`medical_discharge`, '%H:%i'),
    STR_TO_DATE(`financial_discharge`, '%H:%i'),
    STR_TO_DATE(`medicine_dispense`, '%H:%i'),
    CAST(`wait_for_doctor` AS UNSIGNED),
    CAST(`wait_for_billing_mins` AS UNSIGNED),
    CAST(`wait_for_pharmacy` AS UNSIGNED)
FROM bronze.patient_waiting_time_statistics_op;
