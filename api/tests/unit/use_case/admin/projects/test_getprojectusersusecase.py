from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUser, ProjectUserPage, ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, UserCannotReadProjectUsersError
from api.use_cases.admin.projects import GetProjectUsersCommand, GetProjectUsersUseCase, GetProjectUsersUseCaseSuccess

AUTHENTICATED_USER_ID = 7
ORGANIZATION_ID = 42
PROJECT_ID = 3
PROJECT = Project(
    id=PROJECT_ID,
    name="my-project",
    organization_id=ORGANIZATION_ID,
    default=False,
    created=datetime(2030, 1, 1, tzinfo=UTC),
    updated=datetime(2030, 1, 1, tzinfo=UTC),
)
PROJECT_USER_PAGE = ProjectUserPage(
    total=1, data=[ProjectUser(project_id=PROJECT_ID, user_id=11, role=ProjectUserRole.ADMIN, created=datetime(2030, 1, 1, tzinfo=UTC))]
)
COMMAND = GetProjectUsersCommand(
    authenticated_user_id=AUTHENTICATED_USER_ID, organization_id=ORGANIZATION_ID, project_id=PROJECT_ID, offset=10, limit=5
)


@pytest.fixture
def mock_project_repository():
    repository = create_autospec(ProjectRepository, instance=True, spec_set=True)
    repository.get_project_by_id.return_value = PROJECT
    return repository


@pytest.fixture
def mock_project_user_repository():
    return create_autospec(ProjectUserRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_read_project.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_repository, mock_project_user_repository, mock_project_authorization):
    return GetProjectUsersUseCase(
        project_repository=mock_project_repository,
        project_user_repository=mock_project_user_repository,
        project_authorization=mock_project_authorization,
    )


class TestGetProjectUsersUseCase:
    @pytest.mark.asyncio
    async def test_should_return_the_page_of_users_of_the_project_when_the_user_can_read_projects(
        self, use_case, mock_project_repository, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_user_repository.get_project_users_page.return_value = PROJECT_USER_PAGE

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == GetProjectUsersUseCaseSuccess(project_user_page=PROJECT_USER_PAGE)
        mock_project_authorization.can_read_project.assert_awaited_once_with(user_id=AUTHENTICATED_USER_ID)
        mock_project_repository.get_project_by_id.assert_awaited_once_with(project_id=PROJECT_ID)
        mock_project_user_repository.get_project_users_page.assert_awaited_once_with(project_id=PROJECT_ID, limit=5, offset=10)

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_reading_the_project_when_the_user_cannot_read_projects(
        self, use_case, mock_project_repository, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_read_project.return_value = False

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == UserCannotReadProjectUsersError(user_id=AUTHENTICATED_USER_ID)
        mock_project_repository.get_project_by_id.assert_not_awaited()
        mock_project_user_repository.get_project_users_page.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_when_the_project_is_unknown(self, use_case, mock_project_repository, mock_project_user_repository):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = ProjectNotFoundError(id=PROJECT_ID)

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
        mock_project_user_repository.get_project_users_page.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_when_the_project_belongs_to_another_organization(
        self, use_case, mock_project_repository, mock_project_user_repository
    ):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = PROJECT.model_copy(update={"organization_id": 99})

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
        mock_project_user_repository.get_project_users_page.assert_not_awaited()
