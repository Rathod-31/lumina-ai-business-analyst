-- Test adapter only. Never create the simulated identity function in a hosted project.
BEGIN;
DO $$ BEGIN
    IF current_database() <> 'lumina_contract' THEN RAISE EXCEPTION 'Test database required'; END IF;
END $$;
CREATE ROLE lumina_reader NOLOGIN NOSUPERUSER NOBYPASSRLS;
CREATE SCHEMA auth;
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('fixture.actor', true), '')::uuid
$$;
GRANT USAGE ON SCHEMA auth TO lumina_reader;
