from unittest.mock import create_autospec

from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
import pytest
import pytest_asyncio

from api.dependencies import get_my_project_users_use_case_factory
from api.domain.project.entities import ProjectUserRole
from api.domain.project.errors import UserCannotReadProjectUsersError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import ProjectSQLFactory, ProjectUserSQLFactory, UserSQLFactory
from api.use_cases.organizations import GetMyProjectUsersUseCase


def _url(project_id: int) -> str:
    return "/v1" + EndpointRoute.PROJECT_USERS.format(project_id=project_id)


@pytest.fixture
def mock_get_my_project_users_use_case(app):
    mock_use_case = create_autospec(GetMyProjectUsersUseCase, instance=True, spec_set=True)
    app.dependency_overrides[get_my_project_users_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest.fixture
def member(db_session):
    return UserSQLFactory(regular_user=True)


@pytest_asyncio.fixture
async def member_key(db_session, member):
    return await create_key(db_session, name="member_key", user=member, never_expires=True)


@pytest.mark.asyncio(loop_scope="session")
class TestGetMyProjectUsers:
    async def test_should_return_the_users_of_the_project_with_their_role_when_the_user_is_in_it(
        self, client: AsyncClient, db_session, openfga_client, member, member_key
    ):
        # Arrange
        project = ProjectSQLFactory()
        project_admin = ProjectUserSQLFactory(project=project, role=ProjectUserRole.ADMIN)
        ProjectUserSQLFactory(project=project, user=member, role=ProjectUserRole.USER)
        await db_session.flush()
        await openfga_client.write_tuples([ClientTuple(user=f"user:{member.id}", relation="user", object=f"project:{project.id}")])

        # Act
        response = await client.get(url=_url(project.id), headers={"Authorization": f"Bearer {member_key.value}"}, params={"offset": 0, "limit": 10})

        # Assert
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "list"
        assert data["total"] == 2
        assert data["offset"] == 0
        assert data["limit"] == 10
        assert [(item["object"], item["project_id"], item["user_id"], item["role"]) for item in data["data"]] == [
            ("project.user", project.id, project_admin.user_id, "admin"),
            ("project.user", project.id, member.id, "user"),
        ]
        assert all(isinstance(item["created"], int) for item in data["data"])

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_in_the_project(self, client: AsyncClient, db_session, member, member_key):
        # Arrange
        project = ProjectSQLFactory()
        await db_session.flush()

        # Act
        response = await client.get(url=_url(project.id), headers={"Authorization": f"Bearer {member_key.value}"})

        # Assert
        assert response.status_code == 403, response.text
        assert response.json().get("detail") == f"User {member.id} is not allowed to perform this action."

    @pytest.mark.parametrize(
        "headers,expected_status,expected_detail",
        [
            ({}, 401, "Not authenticated"),
            ({"Authorization": "Bearer malformed-token"}, 401, "Invalid API key."),
            ({"Authorization": f"Bearer {INVALID_API_KEY}"}, 401, "Invalid API key."),
        ],
    )
    @pytest.mark.usefixtures("db_session")
    async def test_should_reject_an_unauthenticated_request(self, client: AsyncClient, headers, expected_status, expected_detail):
        # Act
        response = await client.get(url=_url(1), headers=headers)

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestGetMyProjectUsersErrorMapping:
    async def test_should_return_403_when_the_user_cannot_read_the_project(self, client: AsyncClient, member_key, mock_get_my_project_users_use_case):
        # Arrange
        mock_get_my_project_users_use_case.execute.return_value = UserCannotReadProjectUsersError(user_id=7)

        # Act
        response = await client.get(url=_url(999), headers={"Authorization": f"Bearer {member_key.value}"})

        # Assert
        assert response.status_code == 403
        assert response.json().get("detail") == "User 7 is not allowed to perform this action."
