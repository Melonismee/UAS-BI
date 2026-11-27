#!/bin/sh
set -eu
test -n "$NHG_AIRFLOW_DB_PASSWORD"
psql -v ON_ERROR_STOP=1 --set=airflow_password="$NHG_AIRFLOW_DB_PASSWORD" <<'SQL'
SELECT 'CREATE ROLE nhg_airflow LOGIN'
WHERE NOT EXISTS (SELECT FROM pg_roles WHERE rolname='nhg_airflow') \gexec
ALTER ROLE nhg_airflow PASSWORD :'airflow_password';
SELECT 'CREATE DATABASE nhg_airflow OWNER nhg_airflow'
WHERE NOT EXISTS (SELECT FROM pg_database WHERE datname='nhg_airflow') \gexec
REVOKE CONNECT ON DATABASE nhg FROM PUBLIC;
SQL
