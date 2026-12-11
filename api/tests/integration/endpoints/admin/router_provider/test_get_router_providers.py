from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import ProviderSQLFactory, RouterSQLFactory, UserSQLFactory


def _url(router_id: int) -> str:
    return "/v1" + EndpointRoute.ADMIN_ROUTER_PROVIDERS.format(router_id=router_id)


@pytest.mark.asyncio(loop_scope="session")
class TestGetRouterProviders:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_should_list_only_the_providers_of_the_router_of_the_path(self, client: AsyncClient, db_session, grant_platform_admin):
        router = RouterSQLFactory(user=self.admin_user)
        other_router = RouterSQLFactory(user=self.admin_user)
        providers = [ProviderSQLFactory(router=router, user=self.admin_user) for _ in range(2)]
        ProviderSQLFactory(router=other_router, user=self.admin_user)
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)

        response = await client.get(url=_url(router.id), headers={"Authorization": f"Bearer {self.key.value}"})

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "list"
        assert data["total"] == 2
        assert [provider["id"] for provider in data["data"]] == [provider.id for provider in providers]

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        router = RouterSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.get(url=_url(router.id), headers={"Authorization": f"Bearer {key.value}"})

        # Assert
        assert response.status_code == 403, response.text
        assert response.json().get("detail") == f"User {regular_user.id} is not allowed to perform this action."

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    async def test_should_reject_an_unauthenticated_request(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.get(url=_url(1), headers=headers)

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
