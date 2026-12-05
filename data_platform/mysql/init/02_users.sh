#!/bin/bash
# Creates least-privilege application users. Runs automatically on first
# container start (docker-entrypoint-initdb.d), after 01_databases.sql.
# Passwords come from this container's own environment (set via
# docker-compose.yml / .env), never hardcoded here.
set -euo pipefail

mysql -u root -p"${MYSQL_ROOT_PASSWORD}" <<-SQL
    -- pipeline: the only user that writes bronze/silver/gold.
    CREATE USER IF NOT EXISTS 'pipeline'@'%' IDENTIFIED BY '${PIPELINE_DB_PASSWORD}';
    GRANT ALL PRIVILEGES ON bronze.* TO 'pipeline'@'%';
    GRANT ALL PRIVILEGES ON silver.* TO 'pipeline'@'%';
    GRANT ALL PRIVILEGES ON gold.*   TO 'pipeline'@'%';

    -- metabase: read-only, and only on gold. It never sees bronze/silver
    -- (which still carry hashed-but-sensitive identifiers like hn), and
    -- it cannot write anything even in gold.
    CREATE USER IF NOT EXISTS 'metabase'@'%' IDENTIFIED BY '${METABASE_DB_PASSWORD}';
    GRANT SELECT ON gold.* TO 'metabase'@'%';

    FLUSH PRIVILEGES;
SQL
