from alembic import context
from sqlalchemy import create_engine, text
from app.core.config import get_settings
from app.infrastructure.models import Base, SCHEMA

config = context.config
settings = get_settings()
engine = create_engine(config.attributes.get("url") or settings.migration_database_url or settings.database_url)
with engine.connect() as connection:
    # PostgreSQL checks the database CREATE privilege before honouring IF NOT EXISTS, so a least-privilege migration role
    # (schema pre-provisioned by a DBA via scripts/db/init_communication_roles.sql) must only attempt creation when it is missing.
    if connection.execute(text("SELECT 1 FROM information_schema.schemata WHERE schema_name = :s"), {"s": SCHEMA}).first() is None:
        connection.execute(text(f'CREATE SCHEMA "{SCHEMA}"'))
    connection.commit()
    context.configure(
        connection=connection,
        target_metadata=Base.metadata,
        include_schemas=True,
        version_table="alembic_version_communication",
        version_table_schema=SCHEMA,
        include_name=lambda name, type_, parent: name == SCHEMA if type_ == "schema" else True,
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
