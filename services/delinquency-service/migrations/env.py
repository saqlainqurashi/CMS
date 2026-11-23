from alembic import context
from sqlalchemy import create_engine, text

from app.core.config import get_settings
from app.infrastructure.models import metadata

cfg = context.config
url = cfg.attributes.get("url")
if not url:
    settings = get_settings()
    url = settings.migration_database_url or settings.database_url
engine = create_engine(url)
with engine.connect() as conn:
    # Normally pre-created (owned by delinquency_owner) by scripts/db/init_delinquency_roles.sql. Only create it when missing: even
    # IF NOT EXISTS needs database-level CREATE, which the owner role deliberately does not have.
    if not conn.scalar(text("SELECT 1 FROM pg_namespace WHERE nspname = 'delinquency'")):
        conn.execute(text("CREATE SCHEMA delinquency"))
    conn.commit()
    context.configure(
        connection=conn,
        target_metadata=metadata,
        version_table="alembic_version_delinquency",
        version_table_schema="delinquency",
        include_schemas=True,
        include_object=lambda obj, name, type_, reflected, compare_to: type_ != "table" or obj.schema == "delinquency",
    )
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
