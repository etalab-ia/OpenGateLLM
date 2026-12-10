from unittest.mock import AsyncMock, create_autospec

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import _get_plan_authorization, create_plan_use_case_factory
from api.domain.plan import PlanAuthorization
from api.domain.plan.errors import PlanAlreadyExistsError, UserCannotCreatePlanError
from api.domain.router.errors import RouterNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import PlanSQLFactory, RouterSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_PLANS}"


def _valid_body(**overrides) -> dict:
    body = {"name": "new-plan"}
    body.update(overrides)
    return body


@pytest.mark.asyncio(loop_scope="session")
class TestCreatePlan:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory(admin_user=True)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    @pytest.fixture
    def mock_plan_authorization(self, app):
        # No OpenFGA server in the tests: the port answers in its place.
        mock_authorization = create_autospec(PlanAuthorization, instance=True, spec_set=True)
        mock_authorization.can_create_plan.return_value = True
        app.dependency_overrides[_get_plan_authorization] = lambda: mock_authorization
        return mock_authorization

    async def test_should_return_the_plan_when_the_user_is_allowed_to_create_it(self, client: AsyncClient, db_session, mock_plan_authorization):
        # Arrange
        router = RouterSQLFactory()
        await db_session.flush()
        body = _valid_body(policies=[{"router_id": router.id, "tpm": 100}])

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.token}"}, json=body)

        # Assert
        assert response.status_code == 201, response.text
        mock_plan_authorization.can_create_plan.assert_awaited_once_with(user_id=self.admin_user.id)
        data = response.json()
        assert data["object"] == "plan"
        assert data["name"] == "new-plan"
        assert isinstance(data["id"], int)
        assert data["policies"] == [{"router_id": router.id, "tpm": 100, "tpd": None, "rpm": None, "rpd": None}]
        assert "permissions" not in data
        assert isinstance(data["created"], int)
        assert isinstance(data["updated"], int)

    async def test_should_return_422_when_two_policies_target_the_same_router(self, client: AsyncClient, db_session, mock_plan_authorization):
        # Arrange
        router = RouterSQLFactory()
        await db_session.flush()
        body = _valid_body(policies=[{"router_id": router.id, "tpm": 10}, {"router_id": router.id, "tpm": 20}])

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.token}"}, json=body)

        # Assert
        assert response.status_code == 422
        mock_plan_authorization.can_create_plan.assert_not_awaited()

    @pytest.mark.parametrize(
        "body",
        [
            _valid_body(unknown="x"),
            _valid_body(policies=[{"router_id": 1, "type": "tpm", "value": 10}]),
            _valid_body(policies=[{"router_id": 1, "tpm": -1}]),
        ],
    )
    async def test_should_return_422_when_the_body_has_unknown_fields_or_invalid_limits(self, client: AsyncClient, mock_plan_authorization, body):
        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.token}"}, json=body)

        # Assert
        assert response.status_code == 422

    async def test_should_return_404_when_a_policy_router_does_not_exist(self, client: AsyncClient, mock_plan_authorization):
        # Act
        response = await client.post(
            url=URL, headers={"Authorization": f"Bearer {self.key.token}"}, json=_valid_body(policies=[{"router_id": 999999, "tpm": 1}])
        )

        # Assert
        assert response.status_code == 404
        assert response.json().get("detail") == "Model router 999999 not found."

    async def test_should_create_plan_without_policies_when_policies_omitted(self, client: AsyncClient, mock_plan_authorization):
        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.token}"}, json=_valid_body())

        # Assert
        assert response.status_code == 201, response.text
        assert response.json()["policies"] == []

    async def test_should_return_422_when_name_is_blank(self, client: AsyncClient, mock_plan_authorization):
        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.token}"}, json=_valid_body(name="   "))

        # Assert
        assert response.status_code == 422

    async def test_should_return_409_when_the_plan_name_is_taken(self, client: AsyncClient, db_session, mock_plan_authorization):
        # Arrange
        PlanSQLFactory(name="taken")
        router = RouterSQLFactory()
        await db_session.flush()
        body = _valid_body(name="taken", policies=[{"router_id": router.id, "tpm": 100}])

        # Act
        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.token}"}, json=body)

        # Assert
        assert response.status_code == 409
        assert response.json().get("detail") == "Plan taken already exists."

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (UserCannotCreatePlanError(user_id=7), 403, "User 7 is not allowed to perform this action."),
            (PlanAlreadyExistsError(name="existing"), 409, "Plan existing already exists."),
            (RouterNotFoundError(id=5), 404, "Model router 5 not found."),
        ],
    )
    async def test_should_map_each_domain_error_to_its_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[create_plan_use_case_factory] = lambda: mock_use_case

        response = await client.post(url=URL, headers={"Authorization": f"Bearer {self.key.token}"}, json=_valid_body())

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    async def test_should_reject_the_request_when_the_key_is_missing_or_invalid(self, client: AsyncClient, headers, expected_status, expected_detail):
        response = await client.post(url=URL, headers=headers, json=_valid_body())

        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
