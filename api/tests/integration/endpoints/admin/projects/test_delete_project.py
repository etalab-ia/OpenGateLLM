from unittest.mock import create_autospec

from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
from openfga_sdk.models import ReadRequestTupleKey
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import delete_project_use_case_factory
from api.domain.project.entities import ProjectUserRole
from api.domain.project.errors import ProjectIsDefaultError, ProjectNotFoundError, UserCannotDeleteProjectError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.postgres.models import Project as ProjectTable
from api.infrastructure.postgres.models import ProjectUser as ProjectUserTable
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import ProjectSQLFactory, ProjectUserSQLFactory, UserSQLFactory
from api.use_cases.admin.projects import DeleteProjectUseCase


def _url(organization_id: int, project_id: int) -> str:
    return f"/v1{EndpointRoute.ADMIN_PROJECTS.format(organization_id=organization_id)}/{project_id}"


@pytest.fixture
def mock_delete_project_use_case(app):
    mock_use_case = create_autospec(DeleteProjectUseCase, instance=True, spec_set=True)
    app.dependency_overrides[delete_project_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest.fixture
def admin_user(db_session):
    return UserSQLFactory()


@pytest_asyncio.fixture
async def admin_key(db_session, admin_user):
    return await create_key(db_session, name="admin_key", user=admin_user)


@pytest.mark.asyncio(loop_scope="session")
class TestDeleteProject:
    async def test_should_delete_the_project_and_unlink_it_from_its_organization_when_the_user_is_platform_admin(
        self, client: AsyncClient, db_session, openfga_client, grant_platform_admin, admin_user, admin_key
    ):
        # Arrange
        project = ProjectSQLFactory(name="to-delete")
        admin = ProjectUserSQLFactory(project=project, role=ProjectUserRole.ADMIN)
        user = ProjectUserSQLFactory(project=project, role=ProjectUserRole.USER)
        await db_session.flush()
        await grant_platform_admin(admin_user.id)
        await openfga_client.write_tuples(
            [
                ClientTuple(user=f"organization:{project.organization_id}", relation="organization", object=f"project:{project.id}"),
                ClientTuple(user=f"user:{admin.user_id}", relation="admin", object=f"project:{project.id}"),
                ClientTuple(user=f"user:{user.user_id}", relation="user", object=f"project:{project.id}"),
            ]
        )

        # Act
        response = await client.delete(url=_url(project.organization_id, project.id), headers={"Authorization": f"Bearer {admin_key.value}"})

        # Assert
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "project"
        assert data["id"] == project.id
        assert data["name"] == "to-delete"
        assert await db_session.scalar(select(ProjectTable).where(ProjectTable.id == project.id)) is None
        assert await db_session.scalar(select(ProjectUserTable).where(ProjectUserTable.project_id == project.id)) is None
        stored = await openfga_client.read(ReadRequestTupleKey(object=f"project:{project.id}"))
        assert stored.tuples == []

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        project = ProjectSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.delete(url=_url(project.organization_id, project.id), headers={"Authorization": f"Bearer {key.value}"})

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
        response = await client.delete(url=_url(1, 1), headers=headers)

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestDeleteProjectErrorMapping:
    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (ProjectNotFoundError(id=999), 404, "Project 999 not found."),
            (ProjectIsDefaultError(id=999), 409, "Project 999 is the default project of its organization and cannot be removed."),
            (UserCannotDeleteProjectError(user_id=7), 403, "User 7 is not allowed to perform this action."),
        ],
    )
    async def test_error_maps_to_correct_http_status(
        self, client: AsyncClient, admin_key, mock_delete_project_use_case, use_case_result, expected_status, expected_detail
    ):
        # Arrange
        mock_delete_project_use_case.execute.return_value = use_case_result

        # Act
        response = await client.delete(url=_url(1, 999), headers={"Authorization": f"Bearer {admin_key.value}"})

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
