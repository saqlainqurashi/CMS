#!/usr/bin/env bash
# DEVELOPMENT ONLY: set up (or repair) the project's PostgreSQL database on a new machine.
#
#   1. creates the database (default "bank-cms") if it does not exist
#   2. creates every service's DB roles (migrator + runtime), the seeder's owner role and the Delinquency group roles
#   3. sets ALL of their passwords to one throwaway value (default 12345)
#   4. creates each service schema and grants exactly what that service needs
#
# Safe to run repeatedly. Grants on tables that do not exist yet are skipped, so run it AGAIN after the data_seed migration and after each
# service has run its migrations (the services do that on start when RUN_MIGRATIONS=true).
#
# Usage:
#   scripts/setup-dev-db.sh                 # roles + schemas + grants + prints the .env lines
#   scripts/setup-dev-db.sh env             # only print the .env lines
#
# Connection (standard libpq variables; run as a database administrator):
#   PGHOST (default localhost)  PGPORT (default 5432)  PGUSER (default postgres)  PGPASSWORD (if your admin needs one)
#   DB_NAME (default bank-cms)  DEV_DB_PASSWORD (default 12345)
#   ALLOW_REMOTE=1              required if PGHOST is not this machine (this script sets a weak password on purpose)
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
export PGHOST="${PGHOST:-localhost}" PGPORT="${PGPORT:-5432}" PGUSER="${PGUSER:-postgres}"
DB_NAME="${DB_NAME:-bank-cms}"
PW="${DEV_DB_PASSWORD:-12345}"
CMD="${1:-setup}"

env_lines() {
  local h="host.docker.internal:${PGPORT}/${DB_NAME}" p="postgresql+psycopg"
  cat <<EOF

# ---- paste into bank-collection-management-system/.env (the passwords below are the throwaway dev password) ----
IAM_DATABASE_URL=${p}://iam_user:${PW}@${h}
IAM_MIGRATION_DATABASE_URL=${p}://iam_migrator:${PW}@${h}
COLLECTIONS_DATABASE_URL=${p}://collections_user:${PW}@${h}
COLLECTIONS_MIGRATION_DATABASE_URL=${p}://collections_migrator:${PW}@${h}
DELINQUENCY_DATABASE_URL=${p}://delinquency_app:${PW}@${h}
DELINQUENCY_BANKING_DATABASE_URL=${p}://banking_reader:${PW}@${h}
COMMUNICATION_DATABASE_URL=${p}://communication_user:${PW}@${h}
COMMUNICATION_MIGRATION_DATABASE_URL=${p}://communication_migrator:${PW}@${h}
POLICY_STRATEGY_DATABASE_URL=${p}://policy_strategy_user:${PW}@${h}
POLICY_STRATEGY_MIGRATION_DATABASE_URL=${p}://policy_strategy_migrator:${PW}@${h}
SEED_DATABASE_URL=postgresql://seed_owner:${PW}@${h}
SIMULATOR_DATABASE_URL=${p}://simulator_user:${PW}@${h}
SIMULATOR_MIGRATION_DATABASE_URL=${p}://simulator_migrator:${PW}@${h}
INTEGRATION_DATABASE_URL=${p}://integration_user:${PW}@${h}
INTEGRATION_MIGRATION_DATABASE_URL=${p}://integration_migrator:${PW}@${h}
INTEGRATION_BANKING_DATABASE_URL=${p}://banking_reader:${PW}@${h}
# (data_seed/.env and the services' own .env files use localhost instead of host.docker.internal)
EOF
}

if [[ "$CMD" == "env" ]]; then env_lines; exit 0; fi
[[ "$CMD" == "setup" ]] || { echo "Unknown command '$CMD' (use: setup | env)" >&2; exit 2; }

case "$PGHOST" in
  localhost|127.0.0.1|::1|host.docker.internal|/*) ;;
  *) [[ "${ALLOW_REMOTE:-}" == "1" ]] || { echo "Refusing: PGHOST=$PGHOST is not this machine and this script sets a throwaway password. Set ALLOW_REMOTE=1 if you really mean it." >&2; exit 1; } ;;
esac
command -v psql >/dev/null || { echo "psql not found. Install the PostgreSQL client tools first (e.g. brew install libpq && brew link --force libpq)." >&2; exit 1; }

echo "Connecting to ${PGUSER}@${PGHOST}:${PGPORT} ..."
psql -d postgres -qAt -c "SELECT 1" >/dev/null || { echo "Cannot connect as ${PGUSER}. Set PGUSER / PGPASSWORD / PGHOST / PGPORT for an administrator account." >&2; exit 1; }

[[ "$DB_NAME" =~ ^[A-Za-z0-9_-]+$ ]] || { echo "DB_NAME may only contain letters, digits, '_' and '-'." >&2; exit 2; }
if [[ "$(psql -d postgres -qAt -c "SELECT 1 FROM pg_database WHERE datname = '${DB_NAME}'")" != "1" ]]; then
  echo "Creating database \"${DB_NAME}\" ..."
  createdb "$DB_NAME"
fi

echo "Creating roles, schemas and grants in \"${DB_NAME}\" (password: ${PW}) ..."
psql -d "$DB_NAME" -q -v pw="$PW" -f "$HERE/db/dev_roles_and_grants.sql"

cat <<EOF

Done. Next (first time on a new machine), in this order:
  1. data_seed:   cd data_seed && alembic upgrade head          (creates the banking tables as seed_owner)
  2. start the stack (services run their own migrations):  docker compose --profile demo up -d --build
  3. run THIS script again so grants on the newly created tables are applied:  scripts/setup-dev-db.sh
  4. seed identity + demo users + banking data (Super admin -> Data seeding), then sign in as 'cbs' / '12345678'.
EOF
env_lines
