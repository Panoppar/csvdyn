-- Removes the tables from before gold was restructured into dim_/fact_/agg_,
-- so an existing database ends up with only the new set.
DROP TABLE IF EXISTS gold.hours_of_day;
DROP TABLE IF EXISTS gold.calendar;
DROP TABLE IF EXISTS gold.appointment_list;
DROP TABLE IF EXISTS gold.appointment_list_noshow;
DROP TABLE IF EXISTS gold.appointment_not_arrive;
DROP TABLE IF EXISTS gold.drugdispense_by_benefits;
DROP TABLE IF EXISTS gold.outpatientstatistics;
DROP TABLE IF EXISTS gold.referoutstatistic;
DROP TABLE IF EXISTS gold.topdiagnosisreport;
DROP TABLE IF EXISTS gold.top10_diagnosis_ipd;
DROP TABLE IF EXISTS gold.revisit_48hr;
DROP TABLE IF EXISTS gold.revisit_72hr;
DROP TABLE IF EXISTS gold.patient_on_wards;
DROP TABLE IF EXISTS gold.readmit_28day;
DROP TABLE IF EXISTS gold.readmit_24hr;
DROP TABLE IF EXISTS gold.discharged_patient_list;
DROP TABLE IF EXISTS gold.patient_waiting_time_statistics_op;
DROP TABLE IF EXISTS gold.disease_506_catalog;
DROP TABLE IF EXISTS gold.disease_506_icd10_map;
DROP TABLE IF EXISTS gold.dangerous_disease_catalog;
DROP TABLE IF EXISTS gold.dangerous_disease_icd10_map;
DROP TABLE IF EXISTS gold.disease_surveillance_events;
DROP TABLE IF EXISTS gold.revenue_by_payor_opd;
DROP TABLE IF EXISTS gold.revenue_by_payor_ipd;
