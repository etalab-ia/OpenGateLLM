from unittest.mock import AsyncMock, create_autospec

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import _get_plan_authorization, get_plans_use_case_factory
from api.domain.plan import PlanAuthorization
from api.domain.plan.errors import UserCannotReadPlansError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import PlanSQLFactory, UserSQLFactory

URL = f"/v1{EndpointRoute.ADMIN_PLANS}"


@pytest.mark.asyncio(loop_scope="session")
class TestGetPlans:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory(admin_user=True)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    @pytest.fixture
    def mock_plan_authorization(self, app):
        # No OpenFGA server in the tests: the port answers in its place.
        mock_authorization = create_autospec(PlanAuthorization, instance=True, spec_set=True)
        mock_authorization.can_read_plans.return_value = True
        app.dependency_overrides[_get_plan_authorization] = lambda: mock_authorization
        return mock_authorization

    async def test_should_return_the_plans_when_the_user_is_allowed_to_read_them(self, client: AsyncClient, db_session, mock_plan_authorization):
        # Arrange
        PlanSQLFactory(name="plan-a")
        PlanSQLFactory(name="plan-b")
        PlanSQLFactory(name="plan-c")
        await db_session.flush()

        # Act
        response = await client.get(
            url=URL,
            params={"offset": 1, "limit": 1, "sort_by": "name", "sort_order": "desc"},
            headers={"Authorization": f"Bearer {self.key.token}"},
        )

        # Assert
        assert response.status_code == 200, response.text
        mock_plan_authorization.can_read_plans.assert_awaited_once_with(user_id=self.admin_user.id)
        data = response.json()
        assert data["object"] == "list"
        assert data["total"] == 3
        assert data["offset"] == 1
        assert data["limit"] == 1
        assert [plan["name"] for plan in data["data"]] == ["plan-b"]
        assert data["data"][0]["object"] == "plan"
        assert "permissions" not in data["data"][0]

    async def test_should_return_an_empty_list_when_there_is_no_plan(self, client: AsyncClient, mock_plan_authorization):
        # Act
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {self.key.token}"})

        # Assert
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 0
        assert response.json()["data"] == []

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
        response = await client.get(url=URL, headers=headers)

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestGetPlansErrorMapping:
    @pytest_asyncio.fixture(autouse=True)
    async def setup(self, db_session):
        self.admin_user = UserSQLFactory(admin_user=True)
        self.key = await create_key(db_session, name="admin_key", user=self.admin_user)

    async def test_should_map_the_denial_to_403(self, client: AsyncClient, app):
        # Arrange
        mock_use_case = AsyncMock()
        mock_use_case.execute.return_value = UserCannotReadPlansError(user_id=7)
        app.dependency_overrides[get_plans_use_case_factory] = lambda: mock_use_case

        # Act
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {self.key.token}"})

        # Assert
        assert response.status_code == 403
        assert response.json().get("detail") == "User 7 is not allowed to perform this action."
