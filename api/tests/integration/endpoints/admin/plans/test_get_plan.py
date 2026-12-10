from unittest.mock import AsyncMock, create_autospec

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import _get_plan_authorization, get_one_plan_use_case_factory
from api.domain.plan import PlanAuthorization
from api.domain.plan.errors import PlanNotFoundError, UserCannotReadPlanError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import PlanPolicySQLFactory, PlanSQLFactory, RouterSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_PLANS}"


@pytest.mark.asyncio(loop_scope="session")
class TestGetPlan:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory(admin_user=True)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    @pytest.fixture
    def mock_plan_authorization(self, app):
        # No OpenFGA server in the tests: the port answers in its place.
        mock_authorization = create_autospec(PlanAuthorization, instance=True, spec_set=True)
        mock_authorization.can_read_plan.return_value = True
        app.dependency_overrides[_get_plan_authorization] = lambda: mock_authorization
        return mock_authorization

    async def test_should_return_the_plan_when_the_user_is_allowed_to_read_it(self, client: AsyncClient, db_session, mock_plan_authorization):
        # Arrange
        router = RouterSQLFactory()
        plan = PlanSQLFactory(name="my-plan")
        PlanPolicySQLFactory(plan=plan, router=router, tpm=100, tpd=None, rpm=10, rpd=None)
        await db_session.flush()

        # Act
        response = await client.get(url=f"{URL}/{plan.id}", headers={"Authorization": f"Bearer {self.key.token}"})

        # Assert
        assert response.status_code == 200, response.text
        mock_plan_authorization.can_read_plan.assert_awaited_once_with(user_id=self.admin_user.id, plan_id=plan.id)
        data = response.json()
        assert data["object"] == "plan"
        assert data["id"] == plan.id
        assert data["name"] == "my-plan"
        assert data["policies"] == [{"router_id": router.id, "tpm": 100, "tpd": None, "rpm": 10, "rpd": None}]
        assert data["created"] == int(plan.created.timestamp())
        assert data["updated"] == int(plan.updated.timestamp())
        assert "permissions" not in data

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    async def test_should_reject_the_request_when_the_key_is_missing_or_invalid(self, client: AsyncClient, headers, expected_status, expected_detail):
        # Act
        response = await client.get(url=f"{URL}/1", headers=headers)

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestGetPlanErrorMapping:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory(admin_user=True)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (PlanNotFoundError(id=999), 404, "Plan 999 not found."),
            (UserCannotReadPlanError(user_id=7), 403, "User 7 is not allowed to perform this action."),
        ],
    )
    async def test_should_map_each_domain_error_to_its_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        # Arrange
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[get_one_plan_use_case_factory] = lambda: mock_use_case

        # Act
        response = await client.get(url=f"{URL}/999", headers={"Authorization": f"Bearer {self.key.token}"})

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
