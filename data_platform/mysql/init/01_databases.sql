-- Medallion architecture: three databases on one MySQL instance.
-- bronze = raw landing (untyped, 1:1 with de-identified CSV columns)
-- silver = cleaned/typed, one table per bronze table
-- gold   = dashboard-ready aggregates/facts, what Metabase actually reads
CREATE DATABASE IF NOT EXISTS bronze CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS silver CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
CREATE DATABASE IF NOT EXISTS gold   CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;
