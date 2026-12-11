from unittest.mock import create_autospec

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import update_router_providers_use_case_factory
from api.domain.model.errors import (
    InconsistentModelMaxContextLengthError,
    InconsistentModelQosLimitError,
    InconsistentModelVectorSizeError,
    ModelNotFoundError,
)
from api.domain.provider.entities import HostingZone, KeyChange, ProviderUpdateRejectionField
from api.domain.provider.errors import (
    ProviderAlreadyExistsError,
    ProviderInvalidResponseError,
    ProviderNotFoundError,
    ProviderNotReachableError,
    ProvidersUpdateRejectedError,
    ProviderUpdateRejection,
)
from api.domain.router.errors import RouterNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.endpoints.utils import DEFAULT_PROVIDER_URL
from api.tests.integration.factories.sql import ProviderSQLFactory, RouterSQLFactory, UserSQLFactory
from api.tests.unit.use_case.factories import RouterFactory
from api.use_cases.admin.providers import UpdateRouterProvidersUseCase, UpdateRouterProvidersUseCaseSuccess


def _url(router_id: int) -> str:
    return "/v1" + EndpointRoute.ADMIN_ROUTER_PROVIDERS.format(router_id=router_id)


def _item(provider_id: int, **overrides) -> dict:
    """A full update of one provider: every persisted field is required."""
    item = {
        "id": provider_id,
        "timeout": 120,
        "model_hosting_zone": HostingZone.FRA,
        "model_total_params": 8,
        "model_active_params": 2,
        "qos_limit": 5,
    }
    item.update(overrides)
    return item


@pytest.fixture
def mock_update_router_providers_use_case(app):
    mock_use_case = create_autospec(UpdateRouterProvidersUseCase, instance=True, spec_set=True)
    app.dependency_overrides[update_router_providers_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest.fixture
def admin_user(db_session):
    return UserSQLFactory()


@pytest_asyncio.fixture
async def admin_key(db_session, admin_user):
    return await create_key(db_session, name="admin_key", user=admin_user)


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateRouterProviders:
    async def test_should_update_every_provider_of_the_body_and_return_the_router(
        self, client: AsyncClient, db_session, admin_user, admin_key, grant_platform_admin
    ):
        # Arrange
        router = RouterSQLFactory(user=admin_user)
        first_provider = ProviderSQLFactory(router=router, user=admin_user, timeout=30, qos_limit=3)
        second_provider = ProviderSQLFactory(router=router, user=admin_user, timeout=30, qos_limit=3)
        await db_session.flush()
        await grant_platform_admin(admin_user.id)

        # Act
        response = await client.patch(
            url=_url(router.id),
            headers={"Authorization": f"Bearer {admin_key.value}"},
            json={"providers": [_item(first_provider.id, timeout=60), _item(second_provider.id, timeout=90)]},
        )

        # Assert
        assert response.status_code == 200, response.text
        data = response.json()
        assert (data["object"], data["id"]) == ("router", router.id)
        assert [(provider["id"], provider["timeout"], provider["qos_limit"]) for provider in data["providers"]] == [
            (first_provider.id, 60, 5),
            (second_provider.id, 90, 5),
        ]
        assert all("key" not in provider for provider in data["providers"])

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        provider = ProviderSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.patch(
            url=_url(provider.router.id), headers={"Authorization": f"Bearer {key.value}"}, json={"providers": [_item(provider.id)]}
        )

        # Assert
        assert response.status_code == 403, response.text
        assert response.json().get("detail") == f"User {regular_user.id} is not allowed to perform this action."

    async def test_should_reject_the_body_when_a_provider_is_given_twice(self, client: AsyncClient, admin_key, mock_update_router_providers_use_case):
        # Act
        response = await client.patch(url=_url(1), headers={"Authorization": f"Bearer {admin_key.value}"}, json={"providers": [_item(1), _item(1)]})

        # Assert
        assert response.status_code == 422
        mock_update_router_providers_use_case.execute.assert_not_awaited()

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
        response = await client.patch(url=_url(1), headers=headers, json={"providers": [_item(1)]})

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateRouterProvidersKeyChange:
    async def test_should_pass_the_key_change_of_each_item_to_the_use_case(
        self, client: AsyncClient, admin_key, mock_update_router_providers_use_case
    ):
        # Arrange
        mock_update_router_providers_use_case.execute.return_value = UpdateRouterProvidersUseCaseSuccess(RouterFactory())

        # Act
        response = await client.patch(
            url=_url(1),
            headers={"Authorization": f"Bearer {admin_key.value}"},
            json={"providers": [_item(1), _item(2, key=None), _item(3, key="new-key")]},
        )

        # Assert
        assert response.status_code == 200, response.text
        command = mock_update_router_providers_use_case.execute.await_args.args[0]
        assert [(update.provider_id, update.key_change) for update in command.provider_updates] == [
            (1, KeyChange.unchanged()),
            (2, KeyChange.removed()),
            (3, KeyChange.replaced_by("new-key")),
        ]


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateRouterProvidersErrorMapping:
    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (RouterNotFoundError(id=1), 404, "Model router 1 not found."),
        ],
    )
    async def test_should_map_each_router_error_to_its_http_status(
        self, client: AsyncClient, admin_key, mock_update_router_providers_use_case, use_case_result, expected_status, expected_detail
    ):
        # Arrange
        mock_update_router_providers_use_case.execute.return_value = use_case_result

        # Act
        response = await client.patch(url=_url(1), headers={"Authorization": f"Bearer {admin_key.value}"}, json={"providers": [_item(1)]})

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    @pytest.mark.parametrize(
        "cause,expected_status,expected_message",
        [
            (ProviderNotFoundError(id=12), 404, "Model provider 12 not found."),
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
            (
                InconsistentModelQosLimitError(router_id=1, router_name="my-router"),
                400,
                "Inconsistent qos_limit for router 1: its open providers must all have a qos_limit, or none of them.",
            ),
            (
                ProviderAlreadyExistsError(model_name="my-model", url=DEFAULT_PROVIDER_URL, router_id=1),
                409,
                f"Model provider my-model for url {DEFAULT_PROVIDER_URL} already exists for router 1.",
            ),
        ],
    )
    async def test_should_list_the_refused_provider_with_the_status_and_message_of_its_error(
        self, client: AsyncClient, admin_key, mock_update_router_providers_use_case, cause, expected_status, expected_message
    ):
        # Arrange
        mock_update_router_providers_use_case.execute.return_value = ProvidersUpdateRejectedError(
            rejections=[ProviderUpdateRejection(provider_id=12, field=ProviderUpdateRejectionField.KEY, cause=cause)]
        )

        # Act
        response = await client.patch(url=_url(1), headers={"Authorization": f"Bearer {admin_key.value}"}, json={"providers": [_item(12)]})

        # Assert
        assert response.status_code == 400
        assert response.json().get("detail") == [{"provider_id": 12, "field": "key", "status_code": expected_status, "message": expected_message}]

    async def test_should_list_every_refused_provider_in_order(self, client: AsyncClient, admin_key, mock_update_router_providers_use_case):
        # Arrange
        mock_update_router_providers_use_case.execute.return_value = ProvidersUpdateRejectedError(
            rejections=[
                ProviderUpdateRejection(provider_id=12, field=ProviderUpdateRejectionField.ID, cause=ProviderNotFoundError(id=12)),
                ProviderUpdateRejection(provider_id=13, field=None, cause=ModelNotFoundError(name="my-model")),
            ]
        )

        # Act
        response = await client.patch(url=_url(1), headers={"Authorization": f"Bearer {admin_key.value}"}, json={"providers": [_item(12), _item(13)]})

        # Assert
        assert response.status_code == 400
        assert response.json().get("detail") == [
            {"provider_id": 12, "field": "id", "status_code": 404, "message": "Model provider 12 not found."},
            {"provider_id": 13, "field": None, "status_code": 404, "message": "Model my-model not found."},
        ]
