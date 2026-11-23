import httpx
import pytest

from app.core.exceptions import AuthorizationUnavailable, UpstreamUnavailable
from app.core.security import TokenService
from app.infrastructure.context import CollectionsClient
from app.infrastructure.iam import IamClient


@pytest.mark.parametrize("body", [[], {}, {"allowed": "yes"}])
def test_malformed_iam_decision_fails_closed(body):
    import uuid

    transport = httpx.MockTransport(lambda request: httpx.Response(200, json=body))
    iam = IamClient("https://iam.test", TokenService("test-key-at-least-thirty-two-characters"), transport=transport)
    with pytest.raises(AuthorizationUnavailable):
        iam.check(user_id=uuid.uuid4(), permission="communication.create", resource={})
    iam.close()


def test_collections_context_must_match_case_and_version():
    import uuid

    transport = httpx.MockTransport(lambda request: httpx.Response(200, json={"schema_version": 2, "case_id": str(uuid.uuid4())}))
    client = CollectionsClient("https://collections.test", TokenService("test-key-at-least-thirty-two-characters"), transport=transport)
    with pytest.raises(UpstreamUnavailable):
        client.case(uuid.uuid4())
    client.http.close()
