"""Alembic environment: the simulator owns ONLY the `simulator` schema. Banking tables belong to data_seed."""
import os

from alembic import context
from sqlalchemy import create_engine, text

url = os.environ.get("SIMULATOR_MIGRATION_DATABASE_URL") or os.environ.get("SIMULATOR_DATABASE_URL")
if not url:
    raise SystemExit("Set SIMULATOR_MIGRATION_DATABASE_URL (or SIMULATOR_DATABASE_URL)")
engine = create_engine(url)
with engine.connect() as connection:
    # Normally pre-created (owned by the migrator role) by scripts/grants.sql; only create it when missing.
    if not connection.scalar(text("SELECT 1 FROM pg_namespace WHERE nspname = 'simulator'")):
        connection.execute(text("CREATE SCHEMA simulator"))
    connection.commit()
    context.configure(connection=connection, version_table="alembic_version", version_table_schema="simulator")
    with context.begin_transaction():
        context.run_migrations()
    connection.commit()
