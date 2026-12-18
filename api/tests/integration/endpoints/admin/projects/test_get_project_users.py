from unittest.mock import create_autospec

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import get_project_users_use_case_factory
from api.domain.project.entities import ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, UserCannotReadProjectUsersError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import ProjectSQLFactory, ProjectUserSQLFactory, UserSQLFactory
from api.use_cases.admin.projects import GetProjectUsersUseCase


def _url(organization_id: int, project_id: int) -> str:
    return "/v1" + EndpointRoute.ADMIN_PROJECT_USERS.format(organization_id=organization_id, project_id=project_id)


@pytest.fixture
def mock_get_project_users_use_case(app):
    mock_use_case = create_autospec(GetProjectUsersUseCase, instance=True, spec_set=True)
    app.dependency_overrides[get_project_users_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest.fixture
def admin_user(db_session):
    return UserSQLFactory()


@pytest_asyncio.fixture
async def admin_key(db_session, admin_user):
    return await create_key(db_session, name="admin_key", user=admin_user)


@pytest.mark.asyncio(loop_scope="session")
class TestGetProjectUsers:
    async def test_should_return_the_users_of_the_project_with_their_role_when_the_user_is_platform_admin(
        self, client: AsyncClient, db_session, grant_platform_admin, admin_user, admin_key
    ):
        # Arrange
        project = ProjectSQLFactory()
        project_admin = ProjectUserSQLFactory(project=project, role=ProjectUserRole.ADMIN)
        project_user = ProjectUserSQLFactory(project=project, role=ProjectUserRole.USER)
        ProjectUserSQLFactory()
        await db_session.flush()
        await grant_platform_admin(admin_user.id)

        # Act
        response = await client.get(
            url=_url(project.organization_id, project.id), headers={"Authorization": f"Bearer {admin_key.token}"}, params={"offset": 0, "limit": 10}
        )

        # Assert
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "list"
        assert data["total"] == 2
        assert data["offset"] == 0
        assert data["limit"] == 10
        assert [(item["object"], item["project_id"], item["user_id"], item["role"]) for item in data["data"]] == [
            ("project.user", project.id, project_admin.user_id, "admin"),
            ("project.user", project.id, project_user.user_id, "user"),
        ]
        assert all(isinstance(item["created"], int) for item in data["data"])

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        project = ProjectSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.get(url=_url(project.organization_id, project.id), headers={"Authorization": f"Bearer {key.token}"})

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
    @pytest.mark.usefixtures("db_session")
    async def test_should_reject_an_unauthenticated_request(self, client: AsyncClient, headers, expected_status, expected_detail):
        # Act
        response = await client.get(url=_url(1, 1), headers=headers)

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestGetProjectUsersErrorMapping:
    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (ProjectNotFoundError(id=999), 404, "Project 999 not found."),
            (UserCannotReadProjectUsersError(user_id=7), 403, "User 7 is not allowed to perform this action."),
        ],
    )
    async def test_error_maps_to_correct_http_status(
        self, client: AsyncClient, admin_key, mock_get_project_users_use_case, use_case_result, expected_status, expected_detail
    ):
        # Arrange
        mock_get_project_users_use_case.execute.return_value = use_case_result

        # Act
        response = await client.get(url=_url(1, 999), headers={"Authorization": f"Bearer {admin_key.token}"})

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
