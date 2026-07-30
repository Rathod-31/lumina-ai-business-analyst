-- Read-only PostgreSQL user for the SQL-agent path (Phase 4.8).
-- Run once as a superuser against the business database.
CREATE ROLE readonly WITH LOGIN PASSWORD 'readonly';
GRANT CONNECT ON DATABASE business TO readonly;
GRANT USAGE ON SCHEMA public TO readonly;
GRANT SELECT ON ALL TABLES IN SCHEMA public TO readonly;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO readonly;
-- Explicitly ensure no write privileges:
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON ALL TABLES IN SCHEMA public FROM readonly;
