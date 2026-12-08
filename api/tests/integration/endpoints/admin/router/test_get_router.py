from unittest.mock import AsyncMock, create_autospec

from httpx import AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import _get_router_authorization, get_one_router_use_case_factory
from api.domain.router import RouterAuthorization
from api.domain.router.entities import RouterType
from api.domain.router.errors import RouterNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.postgres.models import Provider as ProviderTable
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import ProviderSQLFactory, RouterSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_ROUTERS}"


@pytest.mark.asyncio(loop_scope="session")
class TestGetRouter:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, app, db_session):
        self.admin_user = UserSQLFactory(admin_user=True)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)
        self.mock_router_authorization = create_autospec(RouterAuthorization, instance=True, spec_set=True)
        self.mock_router_authorization.can_read_router.return_value = True
        app.dependency_overrides[_get_router_authorization] = lambda: self.mock_router_authorization

    async def test_should_return_the_router_with_its_providers_when_it_exists(self, client: AsyncClient, db_session):
        # Arrange
        router = RouterSQLFactory(user=self.admin_user, type=RouterType.TEXT_GENERATION, providers=2)
        await db_session.flush()

        # Act
        response = await client.get(
            url=f"{URL}/{router.id}",
            headers={"Authorization": f"Bearer {self.key.token}"},
        )

        # Assert
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["id"] == router.id
        assert data["object"] == "router"
        provider_ids = (
            await db_session.scalars(select(ProviderTable.id).where(ProviderTable.router_id == router.id).order_by(ProviderTable.id))
        ).all()
        assert [provider["id"] for provider in data["providers"]] == provider_ids
        assert all("key" not in provider for provider in data["providers"])
        assert data["created"] == int(router.created.timestamp())
        assert data["updated"] == int(router.updated.timestamp())

    async def test_should_return_the_capabilities_of_its_first_provider_when_it_has_providers(self, client: AsyncClient, db_session):
        # Arrange
        router = RouterSQLFactory(user=self.admin_user, type=RouterType.TEXT_EMBEDDINGS_INFERENCE)
        ProviderSQLFactory(router=router, vector_size=1024, max_context_length=512)
        await db_session.flush()

        # Act
        response = await client.get(url=f"{URL}/{router.id}", headers={"Authorization": f"Bearer {self.key.token}"})

        # Assert
        assert response.status_code == 200, response.text
        assert (response.json()["vector_size"], response.json()["max_context_length"]) == (1024, 512)

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (
                RouterNotFoundError(id=1),
                404,
                "Model router 1 not found.",
            ),
        ],
    )
    async def test_error_maps_to_correct_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[get_one_router_use_case_factory] = lambda: mock_use_case

        response = await client.get(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {self.key.token}"},
        )

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    async def test_should_return_403_when_can_read_router_is_denied(self, client: AsyncClient, db_session):
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)
        self.mock_router_authorization.can_read_router.return_value = False

        response = await client.get(
            url=f"{URL}/1",
            headers={"Authorization": f"Bearer {key.token}"},
        )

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
