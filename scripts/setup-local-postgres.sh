#!/usr/bin/env bash
set -Eeuo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
ENV_FILE="$ROOT_DIR/apps/api/.env"
DB_ROLE="lingaasys360_app"
DB_NAME="lingaasys360_dev"

if [[ -e "$ENV_FILE" ]]; then
  echo "Refusing to overwrite existing apps/api/.env." >&2
  exit 1
fi
if ! command -v openssl >/dev/null 2>&1; then
  echo "OpenSSL is required to generate the local database password." >&2
  exit 1
fi
if ! command -v psql >/dev/null 2>&1; then
  echo "PostgreSQL client tools are not installed." >&2
  exit 1
fi
if ! pg_isready -h 127.0.0.1 -p 5432 -q; then
  echo "Local PostgreSQL is not accepting connections on 127.0.0.1:5432." >&2
  exit 1
fi

DB_PASSWORD="$(openssl rand -hex 32)"
SECRET_ENCRYPTION_KEY="$(openssl rand -base64 32 | tr '+/' '-_' | tr -d '\n')"

sudo -u postgres psql -X -v ON_ERROR_STOP=1 -d postgres <<SQL
DO \$setup\$
BEGIN
  IF NOT EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '$DB_ROLE') THEN
    CREATE ROLE $DB_ROLE LOGIN;
  END IF;
END
\$setup\$;
ALTER ROLE $DB_ROLE WITH LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOREPLICATION PASSWORD '$DB_PASSWORD';
SELECT 'CREATE DATABASE $DB_NAME OWNER $DB_ROLE'
WHERE NOT EXISTS (SELECT 1 FROM pg_database WHERE datname = '$DB_NAME')\gexec
ALTER DATABASE $DB_NAME OWNER TO $DB_ROLE;
SQL

umask 077
{
  printf '%s\n' 'LINGAASYS_ENVIRONMENT=development'
  printf 'LINGAASYS_DATABASE_URL=postgresql+psycopg://%s:%s@127.0.0.1:5432/%s\n' \
    "$DB_ROLE" "$DB_PASSWORD" "$DB_NAME"
  printf '%s\n' 'LINGAASYS_ALLOWED_ORIGINS=["http://127.0.0.1:5173","http://localhost:5173"]'
  printf '%s\n' 'LINGAASYS_SESSION_TTL_MINUTES=30'
  printf 'LINGAASYS_SECRET_ENCRYPTION_KEY=%s\n' "$SECRET_ENCRYPTION_KEY"
  printf '%s\n' 'LINGAASYS_PENDING_AUTH_TTL_MINUTES=5'
  printf '%s\n' 'LINGAASYS_EMAIL_OTP_TTL_MINUTES=5'
  printf '%s\n' 'LINGAASYS_EMAIL_OTP_RESEND_SECONDS=60'
} >"$ENV_FILE"

echo "Local LingaaSys360 PostgreSQL role, database, and apps/api/.env are ready."
echo "The generated database password was not displayed."
