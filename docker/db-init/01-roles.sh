#!/bin/sh
# Runs once, when the database volume is first created. Creates the least-privilege
# roles and the two databases. Passwords come from the environment, never from Git.

psql -v ON_ERROR_STOP=1 --username "$POSTGRES_USER" --dbname postgres \
    -v migrator_password="$NEXUS_DB_MIGRATOR_PASSWORD" \
    -v app_password="$NEXUS_DB_APP_PASSWORD" \
    -v auth_password="$NEXUS_DB_AUTH_PASSWORD" <<'SQL'
-- None of these is a superuser or can bypass Row-Level Security
CREATE ROLE nexus_migrator LOGIN PASSWORD :'migrator_password';
CREATE ROLE nexus_app LOGIN PASSWORD :'app_password';
CREATE ROLE nexus_auth LOGIN PASSWORD :'auth_password';

CREATE DATABASE nexus OWNER nexus_migrator;
-- Used only by the automated tests, which erase it
CREATE DATABASE nexus_test OWNER nexus_migrator;

REVOKE ALL ON DATABASE nexus, nexus_test FROM PUBLIC;
GRANT CONNECT ON DATABASE nexus, nexus_test TO nexus_app, nexus_auth;

-- Only a superuser can add an extension, so it cannot be left to the migrations
\connect nexus
CREATE EXTENSION IF NOT EXISTS vector;
\connect nexus_test
CREATE EXTENSION IF NOT EXISTS vector;
SQL
