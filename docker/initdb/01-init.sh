#!/bin/sh
# Runs once when the PostgreSQL volume is first created (pgvector/pgvector image).
# Creates the pgvector extension and a LOGIN role for the agent's SQL tool. The application
# (`finintel init-db`) later grants this role SELECT on the v_* views only.
set -e
psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname "$POSTGRES_DB" <<-SQL
  CREATE EXTENSION IF NOT EXISTS vector;
  DO \$\$
  BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'finintel_reader') THEN
      CREATE ROLE finintel_reader LOGIN PASSWORD '${FININTEL_READER_PASSWORD:-reader}';
    END IF;
  END
  \$\$;
  ALTER ROLE finintel_reader SET default_transaction_read_only = on;
  ALTER ROLE finintel_reader SET statement_timeout = '3s';
  REVOKE CREATE ON SCHEMA public FROM PUBLIC;
SQL
