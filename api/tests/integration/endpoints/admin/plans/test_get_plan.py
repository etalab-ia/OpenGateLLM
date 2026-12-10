from unittest.mock import AsyncMock

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import get_one_plan_use_case_factory
from api.domain.plan.errors import PlanNotFoundError, UserCannotReadPlanError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import PlanPolicySQLFactory, PlanSQLFactory, RouterSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_PLANS}"


@pytest.mark.asyncio(loop_scope="session")
class TestGetPlan:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory()
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_should_return_the_plan_when_the_user_is_allowed_to_read_it(self, client: AsyncClient, db_session, grant_platform_admin):
        # Arrange
        router = RouterSQLFactory()
        plan = PlanSQLFactory(name="my-plan")
        PlanPolicySQLFactory(plan=plan, router=router, tpm=100, tpd=None, rpm=10, rpd=None)
        await db_session.flush()
        await grant_platform_admin(self.admin_user.id)

        # Act
        response = await client.get(url=f"{URL}/{plan.id}", headers={"Authorization": f"Bearer {self.key.token}"})

        # Assert
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "plan"
        assert data["id"] == plan.id
        assert data["name"] == "my-plan"
        assert data["policies"] == [{"router_id": router.id, "tpm": 100, "tpd": None, "rpm": 10, "rpd": None}]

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

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        plan = PlanSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.get(url=f"{URL}/{plan.id}", headers={"Authorization": f"Bearer {key.token}"})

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
    async def test_should_reject_the_request_when_the_key_is_missing_or_invalid(self, client: AsyncClient, headers, expected_status, expected_detail):
        # Act
        response = await client.get(url=f"{URL}/1", headers=headers)

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
