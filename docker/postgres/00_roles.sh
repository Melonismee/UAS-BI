#!/bin/sh
set -eu
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" \
  --set=etl_password="$NHG_PIPELINE_PASSWORD" \
  --set=reader_password="$NHG_READER_PASSWORD" --set=db_name="$POSTGRES_DB" <<'SQL'
CREATE ROLE nhg_pipeline LOGIN PASSWORD :'etl_password';
CREATE ROLE nhg_reader LOGIN PASSWORD :'reader_password';
REVOKE CREATE ON SCHEMA public FROM PUBLIC;
GRANT CONNECT, CREATE ON DATABASE :"db_name" TO nhg_pipeline;
GRANT CONNECT ON DATABASE :"db_name" TO nhg_reader;
SQL
