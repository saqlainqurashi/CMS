"""The integration service owns ONLY the `integration` schema."""
import os

from alembic import context
from sqlalchemy import create_engine, text

url = os.environ.get("INTEGRATION_MIGRATION_DATABASE_URL") or os.environ.get("INTEGRATION_DATABASE_URL")
if not url:
    raise SystemExit("Set INTEGRATION_MIGRATION_DATABASE_URL (or INTEGRATION_DATABASE_URL)")
engine = create_engine(url)
with engine.connect() as connection:
    # Normally pre-created (owned by the migrator role) by scripts/grants.sql; only create it when missing.
    if not connection.scalar(text("SELECT 1 FROM pg_namespace WHERE nspname = 'integration'")):
        connection.execute(text("CREATE SCHEMA integration"))
    connection.commit()
    context.configure(connection=connection, version_table="alembic_version", version_table_schema="integration")
    with context.begin_transaction():
        context.run_migrations()
    connection.commit()
