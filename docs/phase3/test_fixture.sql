-- Disposable test-only identity shim, never install in a hosted Supabase project.
BEGIN;
DO $$ BEGIN
    IF current_database() <> 'lumina_workspace_read_test' THEN
        RAISE EXCEPTION 'Disposable test database required';
    END IF;
END $$;
CREATE ROLE authenticated NOLOGIN NOSUPERUSER NOBYPASSRLS;
CREATE ROLE anon NOLOGIN NOSUPERUSER NOBYPASSRLS;
CREATE SCHEMA auth;
CREATE FUNCTION auth.uid() RETURNS uuid LANGUAGE sql STABLE AS $$
    SELECT nullif(current_setting('fixture.actor', true), '')::uuid
$$;
CREATE FUNCTION auth.jwt() RETURNS jsonb LANGUAGE sql STABLE AS $$
    SELECT jsonb_build_object('is_anonymous', nullif(current_setting('fixture.anonymous', true), '')::boolean)
$$;
GRANT USAGE ON SCHEMA auth TO authenticated;
