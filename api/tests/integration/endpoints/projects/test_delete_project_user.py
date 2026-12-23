from unittest.mock import create_autospec

from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
from openfga_sdk.models import ReadRequestTupleKey
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import delete_my_project_user_use_case_factory
from api.domain.project.entities import ProjectUserRole
from api.domain.project.errors import (
    ProjectNotFoundError,
    ProjectUserNotFoundError,
    UserCannotDeleteProjectUserError,
    UserNotRemovableFromDefaultProjectError,
)
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.postgres.models import ProjectUser as ProjectUserTable
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import ProjectSQLFactory, ProjectUserSQLFactory, UserSQLFactory
from api.use_cases.organizations import DeleteMyProjectUserUseCase


def _url(project_id: int, user_id: int) -> str:
    return f"/v1{EndpointRoute.PROJECT_USERS.format(project_id=project_id)}/{user_id}"


@pytest.fixture
def mock_delete_my_project_user_use_case(app):
    mock_use_case = create_autospec(DeleteMyProjectUserUseCase, instance=True, spec_set=True)
    app.dependency_overrides[delete_my_project_user_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest.fixture
def member(db_session):
    return UserSQLFactory(regular_user=True)


@pytest_asyncio.fixture
async def member_key(db_session, member):
    return await create_key(db_session, name="member_key", user=member, never_expires=True)


@pytest.mark.asyncio(loop_scope="session")
class TestDeleteProjectUser:
    @pytest.mark.parametrize("admin_of", ["project", "organization"])
    async def test_should_remove_the_user_from_the_project_when_the_requester_is_its_admin(
        self, client: AsyncClient, db_session, openfga_client, member, member_key, admin_of
    ):
        # Arrange
        project = ProjectSQLFactory()
        target = UserSQLFactory(role=member.role, organization=project.organization)
        ProjectUserSQLFactory(project=project, user=target, role=ProjectUserRole.USER)
        await db_session.flush()
        requester_tuples = {
            "project": [ClientTuple(user=f"user:{member.id}", relation="admin", object=f"project:{project.id}")],
            "organization": [
                ClientTuple(user=f"organization:{project.organization_id}", relation="organization", object=f"project:{project.id}"),
                ClientTuple(user=f"user:{member.id}", relation="admin", object=f"organization:{project.organization_id}"),
            ],
        }[admin_of]
        await openfga_client.write_tuples([*requester_tuples, ClientTuple(user=f"user:{target.id}", relation="user", object=f"project:{project.id}")])

        # Act
        response = await client.delete(url=_url(project.id, target.id), headers={"Authorization": f"Bearer {member_key.value}"})

        # Assert
        assert response.status_code == 200, response.text
        assert (response.json()["user_id"], response.json()["role"]) == (target.id, "user")
        stored = await db_session.scalar(
            select(ProjectUserTable).where(ProjectUserTable.project_id == project.id, ProjectUserTable.user_id == target.id)
        )
        assert stored is None
        tuples = await openfga_client.read(ReadRequestTupleKey(user=f"user:{target.id}", object=f"project:{project.id}"))
        assert tuples.tuples == []

    async def test_should_return_403_when_the_requester_is_a_user_of_the_project_but_not_its_admin(
        self, client: AsyncClient, db_session, openfga_client, member, member_key
    ):
        # Arrange
        project_user = ProjectUserSQLFactory()
        await db_session.flush()
        await openfga_client.write_tuples([ClientTuple(user=f"user:{member.id}", relation="user", object=f"project:{project_user.project_id}")])

        # Act
        response = await client.delete(
            url=_url(project_user.project_id, project_user.user_id), headers={"Authorization": f"Bearer {member_key.value}"}
        )

        # Assert
        assert response.status_code == 403, response.text
        assert response.json().get("detail") == f"User {member.id} is not allowed to perform this action."

    async def test_should_return_404_when_the_user_is_not_in_the_project(self, client: AsyncClient, db_session, openfga_client, member, member_key):
        # Arrange
        project = ProjectSQLFactory()
        outsider = UserSQLFactory(role=member.role, organization=project.organization)
        await db_session.flush()
        await openfga_client.write_tuples([ClientTuple(user=f"user:{member.id}", relation="admin", object=f"project:{project.id}")])

        # Act
        response = await client.delete(url=_url(project.id, outsider.id), headers={"Authorization": f"Bearer {member_key.value}"})

        # Assert
        assert response.status_code == 404, response.text
        assert response.json().get("detail") == f"User {outsider.id} is not in project {project.id}."

    async def test_should_return_409_when_the_project_is_the_default_one(self, client: AsyncClient, db_session, openfga_client, member, member_key):
        # Arrange
        project = ProjectSQLFactory(default=True)
        target = UserSQLFactory(role=member.role, organization=project.organization)
        ProjectUserSQLFactory(project=project, user=target)
        await db_session.flush()
        await openfga_client.write_tuples([ClientTuple(user=f"user:{member.id}", relation="admin", object=f"project:{project.id}")])

        # Act
        response = await client.delete(url=_url(project.id, target.id), headers={"Authorization": f"Bearer {member_key.value}"})

        # Assert
        assert response.status_code == 409, response.text
        assert (
            response.json().get("detail")
            == f"User {target.id} cannot be removed from project {project.id}, the default project of their organization."
        )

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
class TestDeleteProjectUserErrorMapping:
    @pytest.mark.parametrize(
        "use_case_result,expected_status,expected_detail",
        [
            (ProjectUserNotFoundError(project_id=999, user_id=11), 404, "User 11 is not in project 999."),
            (ProjectNotFoundError(id=999), 404, "Project 999 not found."),
            (
                UserNotRemovableFromDefaultProjectError(user_id=11, project_id=999),
                409,
                "User 11 cannot be removed from project 999, the default project of their organization.",
            ),
            (UserCannotDeleteProjectUserError(user_id=7), 403, "User 7 is not allowed to perform this action."),
        ],
    )
    async def test_error_maps_to_correct_http_status(
        self, client: AsyncClient, member_key, mock_delete_my_project_user_use_case, use_case_result, expected_status, expected_detail
    ):
        # Arrange
        mock_delete_my_project_user_use_case.execute.return_value = use_case_result

        # Act
        response = await client.delete(url=_url(999, 11), headers={"Authorization": f"Bearer {member_key.value}"})

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
