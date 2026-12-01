-- Creates the auth tables. The app also creates them itself on first start if its
-- role is allowed to; run this instead when the role is locked down.
-- Run ONCE as a Postgres superuser.
-- The app role (the one in AUTH_DATABASE_URL) only gets row access, so a bug in
-- the app can never alter or drop the tables. Change app_role if yours differs.
--
--   psql -d appdb -v app_role=web_app -f sql/auth.sql

CREATE SCHEMA IF NOT EXISTS auth;

CREATE TABLE IF NOT EXISTS auth.users (
    id            bigserial PRIMARY KEY,
    email         text        NOT NULL UNIQUE,   -- stored lowercase by the app
    password_hash text        NOT NULL,          -- bcrypt hash, never the password
    created_at    timestamptz NOT NULL DEFAULT now()
);

CREATE TABLE IF NOT EXISTS auth.sessions (
    token_hash text PRIMARY KEY,                 -- SHA-256 of the cookie token
    user_id    bigint      NOT NULL REFERENCES auth.users (id) ON DELETE CASCADE,
    expires_at timestamptz NOT NULL
);
CREATE INDEX IF NOT EXISTS sessions_expires_at_idx ON auth.sessions (expires_at);

GRANT USAGE ON SCHEMA auth TO :"app_role";
GRANT SELECT, INSERT, UPDATE ON auth.users TO :"app_role";   -- UPDATE: set-password
GRANT SELECT, INSERT, DELETE ON auth.sessions TO :"app_role";
GRANT USAGE ON SEQUENCE auth.users_id_seq TO :"app_role";
