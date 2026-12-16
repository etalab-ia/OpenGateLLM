from unittest.mock import create_autospec

from httpx import AsyncClient
from openfga_sdk.client.models import ClientTuple
import pytest
import pytest_asyncio

from api.dependencies import get_my_projects_use_case_factory
from api.domain.project.errors import UserCannotReadProjectsError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import OrganizationSQLFactory, ProjectSQLFactory, UserSQLFactory
from api.use_cases.organizations import GetMyProjectsUseCase

URL = f"/v1{EndpointRoute.PROJECTS}"


@pytest.fixture
def mock_get_my_projects_use_case(app):
    mock_use_case = create_autospec(GetMyProjectsUseCase, instance=True, spec_set=True)
    app.dependency_overrides[get_my_projects_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest.fixture
def organization(db_session):
    return OrganizationSQLFactory()


@pytest.fixture
def member(db_session, organization):
    return UserSQLFactory(regular_user=True, organization=organization)


@pytest_asyncio.fixture
async def member_key(db_session, member):
    return await create_key(db_session, name="member_key", user=member, never_expires=True)


@pytest.mark.asyncio(loop_scope="session")
class TestGetProjects:
    async def test_should_return_only_the_projects_of_the_organization_of_the_user(
        self, client: AsyncClient, db_session, openfga_client, organization, member, member_key
    ):
        # Arrange
        projects = ProjectSQLFactory.create_batch(2, organization=organization)
        ProjectSQLFactory()
        await db_session.flush()
        await openfga_client.write_tuples([ClientTuple(user=f"user:{member.id}", relation="user", object=f"organization:{organization.id}")])

        # Act
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {member_key.token}"})

        # Assert
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "list"
        assert data["total"] == 2
        assert [project["id"] for project in data["data"]] == [project.id for project in projects]

    async def test_should_not_return_the_projects_of_other_organizations_to_a_platform_admin(
        self, client: AsyncClient, db_session, openfga_client, grant_platform_admin, organization
    ):
        # Arrange
        admin = UserSQLFactory(organization=organization)
        admin_key = await create_key(db_session, name="admin_key", user=admin)
        project = ProjectSQLFactory(organization=organization)
        ProjectSQLFactory()
        await db_session.flush()
        await grant_platform_admin(admin.id)
        await openfga_client.write_tuples([ClientTuple(user=f"user:{admin.id}", relation="user", object=f"organization:{organization.id}")])

        # Act
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {admin_key.token}"})

        # Assert
        assert response.status_code == 200, response.text
        assert [listed["id"] for listed in response.json()["data"]] == [project.id]

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_a_member_of_their_organization_in_openfga(
        self, client: AsyncClient, db_session, member, member_key
    ):
        # Arrange
        await db_session.flush()

        # Act
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {member_key.token}"})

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
        response = await client.get(url=URL, headers=headers)

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestGetProjectsErrorMapping:
    async def test_should_return_403_when_the_user_cannot_read_projects(self, client: AsyncClient, member_key, mock_get_my_projects_use_case):
        # Arrange
        mock_get_my_projects_use_case.execute.return_value = UserCannotReadProjectsError(user_id=7)

        # Act
        response = await client.get(url=URL, headers={"Authorization": f"Bearer {member_key.token}"})

        # Assert
        assert response.status_code == 403
        assert response.json().get("detail") == "User 7 is not allowed to perform this action."
