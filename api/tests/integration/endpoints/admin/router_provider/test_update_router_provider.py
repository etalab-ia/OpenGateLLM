from unittest.mock import create_autospec

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import update_provider_use_case_factory
from api.domain.model.errors import (
    InconsistentModelMaxContextLengthError,
    InconsistentModelQosLimitError,
    InconsistentModelVectorSizeError,
    ModelNotFoundError,
)
from api.domain.provider.entities import HostingZone, KeyChange
from api.domain.provider.errors import (
    ProviderAlreadyExistsError,
    ProviderInvalidResponseError,
    ProviderNotFoundError,
    ProviderNotReachableError,
)
from api.domain.router.errors import RouterNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.endpoints.utils import DEFAULT_PROVIDER_URL
from api.tests.integration.factories.sql import ProviderSQLFactory, RouterSQLFactory, UserSQLFactory
from api.tests.unit.use_case.factories import ProviderFactory
from api.use_cases.admin.providers import UpdateProviderUseCase, UpdateProviderUseCaseSuccess


def _url(router_id: int, provider_id: int) -> str:
    return "/v1" + EndpointRoute.ADMIN_ROUTER_PROVIDERS.format(router_id=router_id) + f"/{provider_id}"


def _valid_body(**overrides) -> dict:
    """A full update payload: every persisted field is required, and the router comes from the path."""
    body = {"timeout": 120, "model_hosting_zone": HostingZone.FRA, "model_total_params": 8, "model_active_params": 2, "qos_limit": 5}
    body.update(overrides)
    return body


@pytest.fixture
def mock_update_provider_use_case(app):
    mock_use_case = create_autospec(UpdateProviderUseCase, instance=True, spec_set=True)
    app.dependency_overrides[update_provider_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest.fixture
def admin_user(db_session):
    return UserSQLFactory()


@pytest_asyncio.fixture
async def admin_key(db_session, admin_user):
    return await create_key(db_session, name="admin_key", user=admin_user)


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateRouterProvider:
    async def test_should_update_the_provider_when_it_belongs_to_the_router_of_the_path(
        self, client: AsyncClient, db_session, admin_user, admin_key, grant_platform_admin
    ):
        # Arrange
        router = RouterSQLFactory(user=admin_user)
        provider = ProviderSQLFactory(router=router, user=admin_user, timeout=30, qos_limit=3)
        await db_session.flush()
        await grant_platform_admin(admin_user.id)

        # Act
        response = await client.patch(url=_url(router.id, provider.id), headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body())

        # Assert
        assert response.status_code == 200, response.text
        data = response.json()
        assert (data["router_id"], data["timeout"], data["qos_limit"]) == (router.id, 120, 5)
        assert "key" not in data

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        provider = ProviderSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.patch(url=_url(provider.router.id, provider.id), headers={"Authorization": f"Bearer {key.token}"}, json=_valid_body())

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
    async def test_should_reject_an_unauthenticated_request(self, client: AsyncClient, db_session, headers, expected_status, expected_detail):
        # Act
        response = await client.patch(url=_url(1, 1), headers=headers, json=_valid_body())

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateRouterProviderKeyChange:
    @pytest.mark.parametrize(
        ("key_in_body", "expected_key_change"),
        [({}, KeyChange.unchanged()), ({"key": None}, KeyChange.removed()), ({"key": "new-key"}, KeyChange.replaced_by("new-key"))],
    )
    async def test_should_pass_the_key_change_of_the_body_to_the_use_case(
        self, client: AsyncClient, admin_key, mock_update_provider_use_case, key_in_body, expected_key_change
    ):
        # Arrange
        mock_update_provider_use_case.execute.return_value = UpdateProviderUseCaseSuccess(ProviderFactory())

        # Act
        response = await client.patch(url=_url(1, 1), headers={"Authorization": f"Bearer {admin_key.token}"}, json=_valid_body(**key_in_body))

        # Assert
        assert response.status_code == 200, response.text
        command = mock_update_provider_use_case.execute.await_args.args[0]
        assert command.key_change == expected_key_change


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateRouterProviderErrorMapping:
    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (ProviderNotFoundError(id=1), 404, "Model provider 1 not found."),
            (
                ProviderNotReachableError(model_name="my-model", status_code=500, detail="error_detail"),
                424,
                "Model provider my-model not reachable (500): error_detail",
            ),
            (ModelNotFoundError(name="my-model"), 404, "Model my-model not found."),
            (
                ProviderInvalidResponseError(model_name="my-model", detail="no embedding returned"),
                424,
                "Model provider my-model returned an invalid response: no embedding returned",
            ),
            (
                InconsistentModelMaxContextLengthError(expected_max_context_length=4096, actual_max_context_length=2048, router_name="my-router"),
                400,
                "Inconsistent max context length for my-router. Expected: 4096. Actual: 2048",
            ),
            (
                InconsistentModelVectorSizeError(expected_vector_size=768, actual_vector_size=384, router_name="my-router"),
                400,
                "Inconsistent vector size for my-router. Expected: 768. Actual: 384",
            ),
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
    async def test_should_map_each_domain_error_to_its_http_status(
        self, client: AsyncClient, admin_key, mock_update_provider_use_case, use_case_result, expected_status, expected_detail
    ):
        # Arrange
        mock_update_provider_use_case.execute.return_value = use_case_result

        # Act
        response = await client.patch(url=_url(1, 1), headers={"Authorization": f"Bearer {admin_key.value}"}, json=_valid_body())

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
