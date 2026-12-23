from unittest.mock import create_autospec

from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
from openfga_sdk.models import ReadRequestTupleKey
import pytest
import pytest_asyncio
from sqlalchemy import select

from api.dependencies import create_my_project_user_use_case_factory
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
from api.use_cases.organizations import CreateMyProjectUserUseCase


def _url(project_id: int) -> str:
    return f"/v1{EndpointRoute.PROJECT_USERS.format(project_id=project_id)}"


@pytest.fixture
def mock_create_my_project_user_use_case(app):
    mock_use_case = create_autospec(CreateMyProjectUserUseCase, instance=True, spec_set=True)
    app.dependency_overrides[create_my_project_user_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest.fixture
def member(db_session):
    return UserSQLFactory(regular_user=True)


@pytest_asyncio.fixture
async def member_key(db_session, member):
    return await create_key(db_session, name="member_key", user=member, never_expires=True)


@pytest.mark.asyncio(loop_scope="session")
class TestCreateProjectUser:
    @pytest.mark.parametrize("admin_of", ["project", "organization"])
    async def test_should_add_the_user_to_the_project_with_its_role_when_the_user_is_its_admin(
        self, client: AsyncClient, db_session, openfga_client, member, member_key, admin_of
    ):
        # Arrange
        project = ProjectSQLFactory()
        new_user = UserSQLFactory(role=member.role, organization=project.organization)
        await db_session.flush()
        admin_tuples = {
            "project": [ClientTuple(user=f"user:{member.id}", relation="admin", object=f"project:{project.id}")],
            "organization": [
                ClientTuple(user=f"organization:{project.organization_id}", relation="organization", object=f"project:{project.id}"),
                ClientTuple(user=f"user:{member.id}", relation="admin", object=f"organization:{project.organization_id}"),
            ],
        }[admin_of]
        await openfga_client.write_tuples(admin_tuples)

        # Act
        response = await client.post(
            url=_url(project.id), json={"user_id": new_user.id, "role": "user"}, headers={"Authorization": f"Bearer {member_key.value}"}
        )

        # Assert
        assert response.status_code == 201, response.text
        data = response.json()
        assert (data["object"], data["project_id"], data["user_id"], data["role"]) == ("project.user", project.id, new_user.id, "user")
        stored = await db_session.scalar(
            select(ProjectUserTable).where(ProjectUserTable.project_id == project.id, ProjectUserTable.user_id == new_user.id)
        )
        assert stored.role == "user"
        tuples = await openfga_client.read(ReadRequestTupleKey(user=f"user:{new_user.id}", relation="user", object=f"project:{project.id}"))
        assert len(tuples.tuples) == 1

    async def test_should_return_403_when_the_user_is_a_user_of_the_project_but_not_its_admin(
        self, client: AsyncClient, db_session, openfga_client, member, member_key
    ):
        # Arrange
        project = ProjectSQLFactory()
        new_user = UserSQLFactory(role=member.role, organization=project.organization)
        await db_session.flush()
        await openfga_client.write_tuples([ClientTuple(user=f"user:{member.id}", relation="user", object=f"project:{project.id}")])

        # Act
        response = await client.post(
            url=_url(project.id), json={"user_id": new_user.id, "role": "user"}, headers={"Authorization": f"Bearer {member_key.value}"}
        )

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
        response = await client.post(url=_url(1), json={"user_id": 1, "role": "user"}, headers=headers)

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
        self, client: AsyncClient, member_key, mock_create_my_project_user_use_case, use_case_result, expected_status, expected_detail
    ):
        # Arrange
        mock_create_my_project_user_use_case.execute.return_value = use_case_result

        # Act
        response = await client.post(url=_url(999), json={"user_id": 11, "role": "user"}, headers={"Authorization": f"Bearer {member_key.value}"})

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail
