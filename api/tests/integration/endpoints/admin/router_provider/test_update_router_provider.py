from unittest.mock import AsyncMock

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import update_provider_use_case_factory
from api.domain.model.errors import InconsistentModelQosLimitError
from api.domain.provider.entities import HostingZone
from api.domain.provider.errors import ProviderAlreadyExistsError, ProviderNotFoundError
from api.domain.router.errors import RouterNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.endpoints.utils import DEFAULT_PROVIDER_URL
from api.tests.integration.factories.sql import ProviderSQLFactory, RouterSQLFactory, UserSQLFactory


def _url(router_id: int, provider_id: int) -> str:
    return "/v1" + EndpointRoute.ADMIN_ROUTER_PROVIDERS.format(router_id=router_id) + f"/{provider_id}"


def _valid_body(**overrides) -> dict:
    """A full update payload: every persisted field is required, and the router comes from the path."""
    body = {"timeout": 120, "model_hosting_zone": HostingZone.FRA, "model_total_params": 8, "model_active_params": 2, "qos_limit": 5}
    body.update(overrides)
    return body


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateRouterProvider:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory(admin_user=True)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_should_update_the_provider_when_it_belongs_to_the_router_of_the_path(self, client: AsyncClient, db_session):
        router = RouterSQLFactory(user=self.admin_user)
        provider = ProviderSQLFactory(router=router, user=self.admin_user, timeout=30, qos_limit=3)
        await db_session.flush()

        response = await client.patch(url=_url(router.id, provider.id), headers={"Authorization": f"Bearer {self.key.token}"}, json=_valid_body())

        assert response.status_code == 200, response.text
        data = response.json()
        assert (data["router_id"], data["timeout"], data["qos_limit"]) == (router.id, 120, 5)

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (ProviderNotFoundError(id=1), 404, "Model provider 1 not found."),
            (RouterNotFoundError(id=1), 404, "Model router 1 not found."),
            (
                ProviderAlreadyExistsError(model_name="my-model", url=DEFAULT_PROVIDER_URL, router_id=1),
                409,
                f"Model provider my-model for url {DEFAULT_PROVIDER_URL} already exists for router 1.",
            ),
            (
                InconsistentModelQosLimitError(router_id=1, router_name="my-router"),
                400,
                "Inconsistent qos_limit for router 1: its open providers must all have a qos_limit, or none of them.",
            ),
        ],
    )
    async def test_should_map_each_domain_error_to_its_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[update_provider_use_case_factory] = lambda: mock_use_case

        response = await client.patch(url=_url(1, 1), headers={"Authorization": f"Bearer {self.key.token}"}, json=_valid_body())

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    async def test_should_reject_a_non_admin_user(self, client: AsyncClient, db_session):
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        response = await client.patch(url=_url(1, 1), headers={"Authorization": f"Bearer {key.token}"}, json=_valid_body())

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
        response = await client.patch(url=_url(1, 1), headers=headers, json=_valid_body())

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
