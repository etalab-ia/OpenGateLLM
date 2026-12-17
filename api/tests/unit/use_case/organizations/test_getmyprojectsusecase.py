from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain import SortOrder
from api.domain.project import ProjectAuthorization, ProjectRepository
from api.domain.project.entities import Project, ProjectPage, ProjectSortField
from api.domain.project.errors import UserCannotReadProjectsError
from api.use_cases.organizations import GetMyProjectsCommand, GetMyProjectsUseCase, GetMyProjectsUseCaseSuccess

AUTHENTICATED_USER_ID = 7
ORGANIZATION_ID = 42
PROJECT = Project(
    id=3,
    name="my-project",
    organization_id=ORGANIZATION_ID,
    default=True,
    created=datetime(2030, 1, 1, tzinfo=UTC),
    updated=datetime(2030, 1, 1, tzinfo=UTC),
)
COMMAND = GetMyProjectsCommand(
    authenticated_user_id=AUTHENTICATED_USER_ID,
    organization_id=ORGANIZATION_ID,
    offset=10,
    limit=5,
    sort_by=ProjectSortField.NAME,
    sort_order=SortOrder.DESC,
)


@pytest.fixture
def mock_project_repository():
    return create_autospec(ProjectRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_read_my_projects.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_repository, mock_project_authorization):
    return GetMyProjectsUseCase(project_repository=mock_project_repository, project_authorization=mock_project_authorization)


class TestGetMyProjectsUseCase:
    @pytest.mark.asyncio
    async def test_should_return_the_page_of_projects_of_the_organization_of_the_user(
        self, use_case, mock_project_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_repository.get_projects_page.return_value = ProjectPage(total=1, data=[PROJECT])

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == GetMyProjectsUseCaseSuccess(project_page=ProjectPage(total=1, data=[PROJECT]))
        mock_project_authorization.can_read_my_projects.assert_awaited_once_with(user_id=AUTHENTICATED_USER_ID, organization_id=ORGANIZATION_ID)
        mock_project_repository.get_projects_page.assert_awaited_once_with(
            organization_id=ORGANIZATION_ID, limit=5, offset=10, sort_by=ProjectSortField.NAME, sort_order=SortOrder.DESC
        )

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_reading_the_projects_when_the_user_cannot_read_them(
        self, use_case, mock_project_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_read_my_projects.return_value = False

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == UserCannotReadProjectsError(user_id=AUTHENTICATED_USER_ID)
        mock_project_repository.get_projects_page.assert_not_awaited()
