#!/bin/sh
set -eu

# 1. Create dedicated Airflow metadata database (ready for Day 6 without wiping volumes)
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    SELECT 'CREATE DATABASE ${AIRFLOW_DB}'
    WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname = '${AIRFLOW_DB}')\gexec
EOSQL

# 2. Initialize Medallion schemas, Audit table, and Defense-in-Depth Read-Only role
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-EOSQL
    -- Medallion & Governance Schemas
    CREATE SCHEMA IF NOT EXISTS bronze;
    CREATE SCHEMA IF NOT EXISTS silver;
    CREATE SCHEMA IF NOT EXISTS gold;
    CREATE SCHEMA IF NOT EXISTS audit;

    -- AI Text-to-SQL Audit Log Table
    CREATE TABLE IF NOT EXISTS audit.audit_query_logs (
        log_id           BIGSERIAL PRIMARY KEY,
        session_id       TEXT,
        user_question    TEXT NOT NULL,
        generated_sql    TEXT,
        guardrail_status TEXT NOT NULL,
        exec_time_ms     INTEGER,
        row_count        INTEGER,
        error_message    TEXT,
        created_at       TIMESTAMPTZ NOT NULL DEFAULT NOW()
    );

    -- Create Read-Only Role for Streamlit Dashboard & AI Text-to-SQL
    DO \$body\$
    BEGIN
        IF NOT EXISTS (SELECT FROM pg_catalog.pg_roles WHERE rolname = '${POSTGRES_READONLY_USER}') THEN
            CREATE ROLE ${POSTGRES_READONLY_USER} LOGIN PASSWORD '${POSTGRES_READONLY_PASSWORD}';
        END IF;
    END
    \$body\$;

    -- Lock down public & non-gold schemas explicitly
    REVOKE ALL ON DATABASE ${POSTGRES_DB} FROM PUBLIC;
    REVOKE ALL ON SCHEMA public, bronze, silver, gold, audit FROM PUBLIC;
    REVOKE ALL ON SCHEMA public, bronze, silver FROM ${POSTGRES_READONLY_USER};

    -- Allow connection + read-only access ONLY to gold schema
    GRANT CONNECT ON DATABASE ${POSTGRES_DB} TO ${POSTGRES_READONLY_USER};
    GRANT USAGE ON SCHEMA gold TO ${POSTGRES_READONLY_USER};
    GRANT SELECT ON ALL TABLES IN SCHEMA gold TO ${POSTGRES_READONLY_USER};

    -- Automatically grant SELECT on all future tables/views created by etl_admin (dbt) in gold
    ALTER DEFAULT PRIVILEGES FOR ROLE ${POSTGRES_USER} IN SCHEMA gold
        GRANT SELECT ON TABLES TO ${POSTGRES_READONLY_USER};

    -- Allow writing audit logs ONLY (no SELECT/DELETE/UPDATE on audit table)
    GRANT USAGE ON SCHEMA audit TO ${POSTGRES_READONLY_USER};
    GRANT INSERT ON TABLE audit.audit_query_logs TO ${POSTGRES_READONLY_USER};
    GRANT USAGE, SELECT ON SEQUENCE audit.audit_query_logs_log_id_seq TO ${POSTGRES_READONLY_USER};

    -- Enforce query timeout & default read-only search path at DB role level
    ALTER ROLE ${POSTGRES_READONLY_USER} SET statement_timeout = '5s';
    ALTER ROLE ${POSTGRES_READONLY_USER} SET search_path = gold;
EOSQL
