from unittest.mock import AsyncMock, create_autospec

from httpx import AsyncClient
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import _get_plan_authorization, delete_plan_use_case_factory
from api.domain.plan import PlanAuthorization
from api.domain.plan.errors import PlanNotFoundError, UserCannotDeletePlanError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.postgres.models import PlanPolicy as PlanPolicyTable
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import PlanPolicySQLFactory, PlanSQLFactory, RouterSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_PLANS}"


@pytest.mark.asyncio(loop_scope="session")
class TestDeletePlan:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory(admin_user=True)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    @pytest.fixture
    def mock_plan_authorization(self, app):
        # No OpenFGA server in the tests: the port answers in its place.
        mock_authorization = create_autospec(PlanAuthorization, instance=True, spec_set=True)
        mock_authorization.can_delete_plan.return_value = True
        app.dependency_overrides[_get_plan_authorization] = lambda: mock_authorization
        return mock_authorization

    async def test_should_delete_the_plan_and_its_policies_when_the_user_is_allowed(self, client: AsyncClient, db_session, mock_plan_authorization):
        # Arrange
        router = RouterSQLFactory()
        plan = PlanSQLFactory(name="my-plan")
        PlanPolicySQLFactory(plan=plan, router=router, tpm=100, tpd=None, rpm=10, rpd=None)
        await db_session.flush()
        plan_id = plan.id

        # Act
        response = await client.delete(url=f"{URL}/{plan_id}", headers={"Authorization": f"Bearer {self.key.token}"})

        # Assert
        assert response.status_code == 200, response.text
        mock_plan_authorization.can_delete_plan.assert_awaited_once_with(user_id=self.admin_user.id, plan_id=plan_id)
        data = response.json()
        assert data["object"] == "plan"
        assert data["id"] == plan_id
        assert data["name"] == "my-plan"
        assert data["policies"] == [{"router_id": router.id, "tpm": 100, "tpd": None, "rpm": 10, "rpd": None}]

        get_response = await client.get(url=f"{URL}/{plan_id}", headers={"Authorization": f"Bearer {self.key.token}"})
        assert get_response.status_code == 404
        remaining_policies = await db_session.execute(select(PlanPolicyTable).where(PlanPolicyTable.plan_id == plan_id))
        assert remaining_policies.scalars().all() == []

    async def test_should_answer_404_when_the_plan_does_not_exist(self, client: AsyncClient, mock_plan_authorization):
        # Act
        response = await client.delete(url=f"{URL}/999999", headers={"Authorization": f"Bearer {self.key.token}"})

        # Assert
        assert response.status_code == 404
        assert response.json().get("detail") == "Plan 999999 not found."

    async def test_should_answer_404_when_the_plan_is_deleted_twice(self, client: AsyncClient, db_session, mock_plan_authorization):
        # Arrange
        plan = PlanSQLFactory(name="twice-plan")
        await db_session.flush()
        headers = {"Authorization": f"Bearer {self.key.token}"}
        await client.delete(url=f"{URL}/{plan.id}", headers=headers)

        # Act
        response = await client.delete(url=f"{URL}/{plan.id}", headers=headers)

        # Assert
        assert response.status_code == 404

    async def test_should_keep_the_plan_when_the_user_is_not_allowed(self, client: AsyncClient, db_session, mock_plan_authorization):
        # Arrange
        mock_plan_authorization.can_delete_plan.return_value = False
        plan = PlanSQLFactory(name="kept-plan")
        await db_session.flush()

        # Act
        response = await client.delete(url=f"{URL}/{plan.id}", headers={"Authorization": f"Bearer {self.key.token}"})

        # Assert
        assert response.status_code == 403
        assert response.json().get("detail") == f"User {self.admin_user.id} is not allowed to perform this action."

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
        response = await client.delete(url=f"{URL}/1", headers=headers)

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestDeletePlanErrorMapping:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory(admin_user=True)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (PlanNotFoundError(id=999), 404, "Plan 999 not found."),
            (UserCannotDeletePlanError(user_id=7), 403, "User 7 is not allowed to perform this action."),
        ],
    )
    async def test_should_map_each_domain_error_to_its_http_status(self, client: AsyncClient, app, use_case_result, expected_status, expected_detail):
        # Arrange
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = use_case_result
        app.dependency_overrides[delete_plan_use_case_factory] = lambda: mock_use_case

        # Act
        response = await client.delete(url=f"{URL}/999", headers={"Authorization": f"Bearer {self.key.token}"})

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
