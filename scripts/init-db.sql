-- Creates the database roles EvalOps uses and hands the current database to the schema owner.
-- Run once per database, as a superuser: psql -d evalops -f scripts/init-db.sql
--
--   evalops_owner   owns the schema and runs migrations.
--   evalops_app     is the API's login. Not a superuser, owns nothing, NOBYPASSRLS: row security always applies.
--   evalops_worker  is the workers' login. Same limits; it finds work only through the claim and sweep functions.
--
-- These passwords are for local development only. Production passwords come from your secret store.

DO $$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'evalops_owner') THEN
    CREATE ROLE evalops_owner LOGIN PASSWORD 'evalops_owner' NOSUPERUSER NOCREATEROLE;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'evalops_app') THEN
    CREATE ROLE evalops_app LOGIN PASSWORD 'evalops_app' NOSUPERUSER NOCREATEROLE NOBYPASSRLS;
  END IF;
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = 'evalops_worker') THEN
    CREATE ROLE evalops_worker LOGIN PASSWORD 'evalops_worker' NOSUPERUSER NOCREATEROLE NOBYPASSRLS;
  END IF;
END
$$;

DO $$
BEGIN
  EXECUTE format('ALTER DATABASE %I OWNER TO evalops_owner', current_database());
END
$$;
ALTER SCHEMA public OWNER TO evalops_owner;
