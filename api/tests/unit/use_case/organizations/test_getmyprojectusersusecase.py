from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectUserRepository
from api.domain.project.entities import ProjectUser, ProjectUserPage, ProjectUserRole
from api.domain.project.errors import UserCannotReadProjectUsersError
from api.use_cases.organizations import GetMyProjectUsersCommand, GetMyProjectUsersUseCase, GetMyProjectUsersUseCaseSuccess

AUTHENTICATED_USER_ID = 7
PROJECT_ID = 3
PROJECT_USER_PAGE = ProjectUserPage(
    total=1, data=[ProjectUser(project_id=PROJECT_ID, user_id=11, role=ProjectUserRole.USER, created=datetime(2030, 1, 1, tzinfo=UTC))]
)
COMMAND = GetMyProjectUsersCommand(authenticated_user_id=AUTHENTICATED_USER_ID, project_id=PROJECT_ID, offset=10, limit=5)


@pytest.fixture
def mock_project_user_repository():
    return create_autospec(ProjectUserRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_read_my_project.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_user_repository, mock_project_authorization):
    return GetMyProjectUsersUseCase(project_user_repository=mock_project_user_repository, project_authorization=mock_project_authorization)


class TestGetMyProjectUsersUseCase:
    @pytest.mark.asyncio
    async def test_should_return_the_page_of_users_of_the_project_when_the_user_can_read_it(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_user_repository.get_project_users_page.return_value = PROJECT_USER_PAGE

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == GetMyProjectUsersUseCaseSuccess(project_user_page=PROJECT_USER_PAGE)
        mock_project_authorization.can_read_my_project.assert_awaited_once_with(user_id=AUTHENTICATED_USER_ID, project_id=PROJECT_ID)
        mock_project_user_repository.get_project_users_page.assert_awaited_once_with(project_id=PROJECT_ID, limit=5, offset=10)

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_reading_the_users_when_the_user_cannot_read_the_project(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_read_my_project.return_value = False

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == UserCannotReadProjectUsersError(user_id=AUTHENTICATED_USER_ID)
        mock_project_user_repository.get_project_users_page.assert_not_awaited()
