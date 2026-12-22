from unittest.mock import create_autospec

from httpx import AsyncClient
import pytest
import pytest_asyncio

from api.dependencies import get_projects_use_case_factory
from api.domain.project.errors import UserCannotReadProjectsError
from api.infrastructure.fastapi.routes import EndpointRoute
from api.tests.helpers import INVALID_API_KEY, create_key
from api.tests.integration.factories.sql import OrganizationSQLFactory, ProjectSQLFactory, UserSQLFactory
from api.use_cases.admin.projects import GetProjectsUseCase

UNKNOWN_ORGANIZATION_ID = 999_999


def _url(organization_id: int) -> str:
    return f"/v1{EndpointRoute.ADMIN_PROJECTS.format(organization_id=organization_id)}"


@pytest.fixture
def mock_get_projects_use_case(app):
    mock_use_case = create_autospec(GetProjectsUseCase, instance=True, spec_set=True)
    app.dependency_overrides[get_projects_use_case_factory] = lambda: mock_use_case
    return mock_use_case


@pytest.fixture
def admin_user(db_session):
    return UserSQLFactory()


@pytest_asyncio.fixture
async def admin_key(db_session, admin_user):
    return await create_key(db_session, name="admin_key", user=admin_user)


@pytest.mark.asyncio(loop_scope="session")
class TestGetOrganizationProjects:
    async def test_should_return_the_projects_of_the_organization_paginated_when_the_user_is_platform_admin(
        self, client: AsyncClient, db_session, grant_platform_admin, admin_user, admin_key
    ):
        # Arrange
        organization = OrganizationSQLFactory()
        projects = ProjectSQLFactory.create_batch(3, organization=organization)
        ProjectSQLFactory()
        await db_session.flush()
        await grant_platform_admin(admin_user.id)

        # Act
        response = await client.get(
            url=_url(organization.id),
            headers={"Authorization": f"Bearer {admin_key.value}"},
            params={"offset": 1, "limit": 1, "sort_by": "id", "sort_order": "asc"},
        )

        # Assert
        assert response.status_code == 200, response.text
        data = response.json()
        assert data["object"] == "list"
        assert data["total"] == 3
        assert data["offset"] == 1
        assert data["limit"] == 1
        assert [project["id"] for project in data["data"]] == [projects[1].id]
        assert data["data"][0]["object"] == "project"
        assert data["data"][0]["organization_id"] == organization.id

    async def test_should_return_an_empty_list_when_the_organization_is_unknown(
        self, client: AsyncClient, grant_platform_admin, admin_user, admin_key
    ):
        # Arrange
        await grant_platform_admin(admin_user.id)

        # Act
        response = await client.get(url=_url(UNKNOWN_ORGANIZATION_ID), headers={"Authorization": f"Bearer {admin_key.value}"})

        # Assert
        assert response.status_code == 200, response.text
        assert response.json()["total"] == 0
        assert response.json()["data"] == []

    @pytest.mark.usefixtures("openfga_client")
    async def test_should_return_403_when_the_user_is_not_platform_admin(self, client: AsyncClient, db_session):
        # Arrange
        organization = OrganizationSQLFactory()
        regular_user = UserSQLFactory(regular_user=True)
        key = await create_key(db_session, name="regular_user_key", user=regular_user, never_expires=True)

        # Act
        response = await client.get(url=_url(organization.id), headers={"Authorization": f"Bearer {key.value}"})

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
        response = await client.get(url=_url(1), headers=headers)

        # Assert
        assert response.status_code == expected_status
        assert response.json().get("detail") == expected_detail


@pytest.mark.asyncio(loop_scope="session")
class TestGetOrganizationProjectsErrorMapping:
    async def test_should_return_403_when_the_user_cannot_read_projects(self, client: AsyncClient, admin_key, mock_get_projects_use_case):
        # Arrange
        mock_get_projects_use_case.execute.return_value = UserCannotReadProjectsError(user_id=7)

        # Act
        response = await client.get(url=_url(1), headers={"Authorization": f"Bearer {admin_key.value}"})

        # Assert
        assert response.status_code == 403
        assert response.json().get("detail") == "User 7 is not allowed to perform this action."
