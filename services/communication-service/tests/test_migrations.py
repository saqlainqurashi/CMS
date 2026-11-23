from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text


def test_migration_roundtrip_owned_schema_only(test_url):
    cfg = Config(str(Path(__file__).parents[1] / "alembic.ini"))
    cfg.set_main_option("script_location", str(Path(__file__).parents[1] / "migrations"))
    cfg.attributes["url"] = test_url
    engine = create_engine(test_url)
    with engine.begin() as c:
        c.execute(text("CREATE SCHEMA untouched_upstream"))
        c.execute(text("CREATE TABLE untouched_upstream.sentinel (id integer PRIMARY KEY)"))
        c.execute(text("INSERT INTO untouched_upstream.sentinel VALUES (1)"))
    command.downgrade(cfg, "base")
    command.upgrade(cfg, "head")
    command.check(cfg)
    with engine.connect() as c:
        assert c.scalar(text("SELECT id FROM untouched_upstream.sentinel")) == 1
        assert c.scalar(text("SELECT count(*) FROM communication.alembic_version_communication")) == 1
    engine.dispose()
