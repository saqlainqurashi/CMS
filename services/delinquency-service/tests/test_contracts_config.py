import json
from pathlib import Path

import pytest
from pydantic import ValidationError

from app.core.config import Settings
from app.schemas.contracts import DelinquencyEvent

BASE = dict(
    database_url="postgresql+psycopg://test@localhost/test",
    banking_database_url="postgresql+psycopg://reader@localhost/test",
    banking_run_id="explicit-test-run",
    jwt_secret_key="test-only-secret-0123456789-abcdefghijklmnop",
    _env_file=None,
)


@pytest.mark.parametrize(
    "override",
    [
        dict(banking_schema="public; DROP SCHEMA iam"),
        dict(mode="mixed"),
        dict(app_env="production"),
        dict(jwt_secret_key="short"),
        dict(database_url="sqlite:///test.db"),
        dict(branch_scope_map={"BR1": {"portfolio_id": "PF-CARDS"}}),
        dict(internal_identities={"svc-delinquency-service": ["reconcile"]}),
        dict(internal_identities={"worker": ["all"]}),
    ],
)
def test_unsafe_configuration_rejected(override):
    with pytest.raises(ValidationError):
        Settings(**{**BASE, **override})


def test_outgoing_examples_and_schema_match_runtime_contract():
    root = Path(__file__).resolve().parents[1] / "contracts"
    assert json.loads((root / "delinquency-event-v1.schema.json").read_text()) == DelinquencyEvent.model_json_schema()
    examples = list((root / "examples").glob("*.json"))
    assert len(examples) == 4
    for path in examples:
        event = DelinquencyEvent.model_validate_json(path.read_text())
        assert event.account_id == event.current.account_id
        assert event.schema_version == 1
