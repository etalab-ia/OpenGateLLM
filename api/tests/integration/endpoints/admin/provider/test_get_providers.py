from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import ProviderSQLFactory, RouterSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_PROVIDERS}"


@pytest.mark.asyncio(loop_scope="session")
class TestGetProviders:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_happy_path_without_params(self, client: AsyncClient, db_session, grant_platform_admin):
        router = RouterSQLFactory(user=self.admin_user)
        for i in range(1, 8):
            ProviderSQLFactory(router=router, model_name=f"model_{i}", key="secret-key", basic_auth={"username": "u", "password": "p"})
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)

        response = await client.get(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "list"
        assert data["total"] == 7
        assert data["offset"] == 0
        assert data["limit"] == 10
        assert len(data["data"]) == 7
        assert "key" not in data["data"][0]
        assert "basic_auth" not in data["data"][0]

    async def test_happy_path_with_params(self, client: AsyncClient, db_session, grant_platform_admin):
        router = RouterSQLFactory(user=self.admin_user)
        for i in range(1, 8):
            ProviderSQLFactory(router=router, model_name=f"model_{i}")
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)

        response = await client.get(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            params={"offset": 3, "limit": 3},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "list"
        assert data["total"] == 7
        assert data["offset"] == 3
        assert data["limit"] == 3
        assert len(data["data"]) == 3

    async def test_pagination_limit_should_be_less_than_100(self, client: AsyncClient):
        response = await client.get(
            url=URL,
            headers={"Authorization": f"Bearer {self.key.value}"},
            params={"offset": 0, "limit": 101},
        )

        assert response.status_code == 422, response.text
        assert response.json().get("detail")[0]["msg"] == "Input should be less than or equal to 100"

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {key.value}"})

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
    async def test_auth(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.get(url=URL, headers=headers)

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
