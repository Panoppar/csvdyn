-- A static reference/dimension table -- NOT patient data, and not an
-- aggregation of any fact table (it's a literal fixed list of the 24
-- hours), so it's exempt from the "row-level, no GROUP BY" rule the
-- rest of pipeline/sql/gold/*.sql follows. Exists so an hourly chart
-- (e.g. OPD visits by hour of day) can LEFT JOIN against it and show
-- every hour, including ones with zero matching rows, instead of
-- GROUP BY silently dropping hours that have no data at all.
CREATE TABLE IF NOT EXISTS gold.hours_of_day (
    `hour_of_day` TINYINT PRIMARY KEY,
    `hour_label` CHAR(5)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

TRUNCATE TABLE gold.hours_of_day;

INSERT INTO gold.hours_of_day (`hour_of_day`, `hour_label`) VALUES
    (0, '00:00'), (1, '01:00'), (2, '02:00'), (3, '03:00'),
    (4, '04:00'), (5, '05:00'), (6, '06:00'), (7, '07:00'),
    (8, '08:00'), (9, '09:00'), (10, '10:00'), (11, '11:00'),
    (12, '12:00'), (13, '13:00'), (14, '14:00'), (15, '15:00'),
    (16, '16:00'), (17, '17:00'), (18, '18:00'), (19, '19:00'),
    (20, '20:00'), (21, '21:00'), (22, '22:00'), (23, '23:00');
