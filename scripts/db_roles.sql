-- Run once as a database administrator, then point DATABASE_URL at the gb_app role.
-- Row-level security does NOT apply to superusers or roles with BYPASSRLS, so the app must never connect as one.
-- Migrations (alembic upgrade head) run as the schema owner; the app runs as gb_app.
CREATE ROLE gb_app LOGIN PASSWORD 'change-me' NOSUPERUSER NOBYPASSRLS NOCREATEDB NOCREATEROLE;
GRANT USAGE ON SCHEMA public TO gb_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO gb_app;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO gb_app;
-- tables created by later migrations:
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO gb_app;
ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO gb_app;
