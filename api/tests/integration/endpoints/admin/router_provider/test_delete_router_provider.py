from unittest.mock import AsyncMock

from httpx import AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import delete_provider_use_case_factory
from api.domain.provider.errors import ProviderNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.postgres.models import Provider as ProviderTable
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import ProviderSQLFactory, RouterSQLFactory, UserSQLFactory


def _url(router_id: int, provider_id: int) -> str:
    return "/v1" + EndpointRoute.ADMIN_ROUTER_PROVIDERS.format(router_id=router_id) + f"/{provider_id}"


@pytest.mark.asyncio(loop_scope="session")
class TestDeleteRouterProvider:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory(admin_user=True)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_should_delete_the_provider_when_it_belongs_to_the_router_of_the_path(self, client: AsyncClient, db_session):
        router = RouterSQLFactory(user=self.admin_user)
        provider = ProviderSQLFactory(router=router, user=self.admin_user)
        await db_session.flush()
        provider_id = provider.id

        response = await client.delete(url=_url(router.id, provider_id), headers={"Authorization": f"Bearer {self.key.token}"})

        assert response.status_code == 200, response.text
        assert response.json()["id"] == provider_id
        assert await db_session.scalar(select(ProviderTable.id).where(ProviderTable.id == provider_id)) is None

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [(ProviderNotFoundError(id=1), 404, "Model provider 1 not found.")],
    )
    async def test_should_map_each_domain_error_to_its_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[delete_provider_use_case_factory] = lambda: mock_use_case

        response = await client.delete(url=_url(1, 1), headers={"Authorization": f"Bearer {self.key.token}"})

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    async def test_should_reject_a_non_admin_user(self, client: AsyncClient, db_session):
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        response = await client.delete(url=_url(1, 1), headers={"Authorization": f"Bearer {key.token}"})

        assert response.status_code == 403, response.text

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    async def test_should_reject_an_unauthenticated_request(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.delete(url=_url(1, 1), headers=headers)

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
