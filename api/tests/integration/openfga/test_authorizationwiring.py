from openfga_sdk.client.models import ClientTuple
import pytest
import pytest_asyncio

from api.dependencies import _authorization_client
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import create_key
from api.tests.integration.factories.sql import UserSQLFactory
from api.tests.integration.globalcontext import override_global_context

ROUTES = [
    pytest.param(EndpointRoute.ADMIN_ROUTERS, id="routers"),
    pytest.param(EndpointRoute.ADMIN_PROVIDERS, id="providers"),
    pytest.param(EndpointRoute.ADMIN_USERS, id="users"),
    pytest.param(EndpointRoute.ADMIN_ROLES, id="roles"),
    pytest.param(EndpointRoute.ADMIN_ORGANIZATIONS, id="organizations"),
]


@pytest.fixture(autouse=True)
def lifespan_openfga_client(app, openfga_client):
    """No override of _authorization_client: the routes reach OpenFGA through it, from the client the lifespan sets in production."""
    del app.dependency_overrides[_authorization_client]
    with override_global_context(openfga_client=openfga_client):
        yield


@pytest_asyncio.fixture
async def platform_admin_key(db_session, openfga_client) -> str:
    user = UserSQLFactory()
    key = await create_key(db_session, name="platform_admin_key", user=user)
    await openfga_client.write_tuples([ClientTuple(user=f"user:{user.id}", relation="admin", object="platform:api")])
    return key.token


@pytest_asyncio.fixture
async def other_user_key(db_session) -> str:
    user = UserSQLFactory()
    key = await create_key(db_session, name="other_user_key", user=user)
    return key.token


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("route", ROUTES)
async def test_should_allow_the_request_when_the_user_is_platform_admin(client, platform_admin_key, route):
    # Act
    response = await client.get(f"/v1{route}", headers={"Authorization": f"Bearer {platform_admin_key}"})

    # Assert
    assert response.status_code == 200, response.text


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("route", ROUTES)
@pytest.mark.usefixtures("platform_admin_key")
async def test_should_refuse_the_request_when_the_user_is_not_platform_admin(client, other_user_key, route):
    # Act
    response = await client.get(f"/v1{route}", headers={"Authorization": f"Bearer {other_user_key}"})

    # Assert
    assert response.status_code == 403, response.text
