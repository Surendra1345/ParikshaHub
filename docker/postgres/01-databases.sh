#!/bin/sh
# Runs once, when the PostgreSQL volume is first created.
# One database and one login per service; no login can connect to another service's database.
set -eu
for service in registration allocation exam results notify; do
  psql -v ON_ERROR_STOP=1 -v password="$SERVICE_DB_PASSWORD" --username "$POSTGRES_USER" --dbname postgres <<SQL
CREATE ROLE ${service}_user LOGIN PASSWORD :'password';
CREATE DATABASE ${service}_db OWNER ${service}_user;
REVOKE CONNECT, TEMPORARY ON DATABASE ${service}_db FROM PUBLIC;
SQL
done
