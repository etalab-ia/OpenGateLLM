from unittest.mock import AsyncMock

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import get_one_provider_use_case_factory
from api.domain.provider.errors import ProviderNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import ProviderSQLFactory, RouterSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_PROVIDERS}"


@pytest.mark.asyncio(loop_scope="session")
class TestGetProvider:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_happy_path(self, client: AsyncClient, db_session, grant_platform_admin):
        router = RouterSQLFactory(user=self.admin_user)
        provider = ProviderSQLFactory(
            router=router,
            user=self.admin_user,
            key="secret-key",
            basic_auth={"username": "u", "password": "p"},
            max_context_length=4096,
            vector_size=768,
        )
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)

        response = await client.get(
            url=f"{URL}/{provider.id}",
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == 200, response.text
        data = response.json()
        assert data["id"] == provider.id
        assert data["object"] == "provider"
        assert data["max_context_length"] == 4096
        assert data["vector_size"] == 768
        assert data["created"] == int(provider.created.timestamp())
        assert data["updated"] == int(provider.updated.timestamp())
        assert "key" not in data
        assert "basic_auth" not in data

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (
                ProviderNotFoundError(id=1),
                404,
                "Model provider 1 not found.",
            ),
        ],
    )
    async def test_error_maps_to_correct_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[get_one_provider_use_case_factory] = lambda: mock_use_case

        response = await client.get(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {self.key.value}"},
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        provider = ProviderSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.get(url=f"{URL}/{provider.id}", headers={"Authorization": f"Bearer {key.token}"})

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
        response = await client.get(url=f"{URL}/1", headers=headers)

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
