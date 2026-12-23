from unittest.mock import create_autospec

from httpx import AsyncClient
from openfga_sdk.models import ReadRequestTupleKey
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import create_project_user_use_case_factory
from api.domain.project.errors import (
    ProjectNotFoundError,
    ProjectUserAlreadyExistsError,
    UserCannotCreateProjectUserError,
    UserNotInProjectOrganizationError,
)
from api.domain.user.errors import UserNotFoundError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.postgres.models import ProjectUser as ProjectUserTable
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import ProjectSQLFactory, UserSQLFactory
from api.use_cases.admin.projects import CreateProjectUserUseCase


def _url(organization_id: int, project_id: int) -> str:
    return f"/v1{EndpointRoute.ADMIN_PROJECT_USERS.format(organization_id=organization_id, project_id=project_id)}"


@pytest.fixture
def mock_create_project_user_use_case(app):
    mock_use_case = create_autospec(CreateProjectUserUseCase, instance=True, spec_set=True)
    app.dependency_overrides[create_project_user_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest.fixture
def admin_user(db_session):
    return UserSQLFactory()


@pytest_asyncio.fixture
async def admin_key(db_session, admin_user):
    return await create_key(db_session, name="admin_key", user=admin_user)


@pytest.mark.asyncio(loop_scope="session")
class TestCreateProjectUser:
    async def test_should_add_the_user_to_the_project_with_its_role_when_the_user_is_platform_admin(
        self, client: AsyncClient, db_session, openfga_client, grant_platform_admin, admin_user, admin_key
    ):
        # Arrange
        project = ProjectSQLFactory()
        new_user = UserSQLFactory(regular_user=True, organization=project.organization)
        await db_session.flush()
        await grant_platform_admin(admin_user.id)

        # Act
        response = await client.post(
            url=_url(project.organization_id, project.id),
            json={"user_id": new_user.id, "role": "admin"},
            headers={"Authorization": f"Bearer {admin_key.value}"},
        )

        # Assert
        assert response.status_code == 201, response.text
        data = response.json()
        assert (data["object"], data["project_id"], data["user_id"], data["role"]) == ("project.user", project.id, new_user.id, "admin")
        stored = await db_session.scalar(
            select(ProjectUserTable).where(ProjectUserTable.project_id == project.id, ProjectUserTable.user_id == new_user.id)
        )
        assert stored.role == "admin"
        tuples = await openfga_client.read(ReadRequestTupleKey(object=f"project:{project.id}"))
        assert [(stored.key.user, stored.key.relation) for stored in tuples.tuples] == [(f"user:{new_user.id}", "admin")]

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        project = ProjectSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.post(
            url=_url(project.organization_id, project.id),
            json={"user_id": regular_user.id, "role": "user"},
            headers={"Authorization": f"Bearer {key.value}"},
        )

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
        response = await client.post(url=_url(1, 1), json={"user_id": 1, "role": "user"}, headers=headers)

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestCreateProjectUserErrorMapping:
    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (ProjectNotFoundError(id=999), 404, "Project 999 not found."),
            (UserNotFoundError(id=11), 404, "User 11 not found."),
            (UserNotInProjectOrganizationError(user_id=11, project_id=999), 409, "User 11 does not belong to the organization of project 999."),
            (ProjectUserAlreadyExistsError(project_id=999, user_id=11), 409, "User 11 is already in project 999."),
            (UserCannotCreateProjectUserError(user_id=7), 403, "User 7 is not allowed to perform this action."),
        ],
    )
    async def test_error_maps_to_correct_http_status(
        self, client: AsyncClient, admin_key, mock_create_project_user_use_case, use_case_result, expected_status, expected_detail
    ):
        # Arrange
        mock_create_project_user_use_case.execute.return_value = use_case_result

        # Act
        response = await client.post(url=_url(1, 999), json={"user_id": 11, "role": "user"}, headers={"Authorization": f"Bearer {admin_key.value}"})

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
