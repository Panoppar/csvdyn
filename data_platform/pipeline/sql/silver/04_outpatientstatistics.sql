-- DROP + CREATE (not CREATE IF NOT EXISTS + TRUNCATE) so a schema
-- change here always takes effect on the next rebuild -- silver is a
-- full TRUNCATE+INSERT SELECT rebuild every run anyway, so dropping
-- the table loses nothing that INSERT SELECT doesn't immediately
-- restore from bronze.
DROP TABLE IF EXISTS silver.outpatientstatistics;

CREATE TABLE silver.outpatientstatistics (
    `no` INT,
    `date` DATE,
    `hn` CHAR(64),
    `vn` CHAR(64),
    `age` VARCHAR(10),
    `icd10` VARCHAR(16),
    `payor` VARCHAR(64),
    `dc_date` DATE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

INSERT INTO silver.outpatientstatistics (`no`, `date`, `hn`, `vn`, `age`, `icd10`, `payor`, `dc_date`)
SELECT
    CAST(`no` AS UNSIGNED),
    STR_TO_DATE(`date`, '%d/%m/%Y'),
    NULLIF(`hn`, ''),
    NULLIF(`vn`, ''),
    NULLIF(`age`, ''),
    NULLIF(`icd10`, ''),
    NULLIF(`payor`, ''),
    STR_TO_DATE(`dc_date`, '%d/%m/%Y')
FROM bronze.outpatientstatistics;
