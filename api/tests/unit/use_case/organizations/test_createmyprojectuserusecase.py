from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectUserRepository
from api.domain.project.entities import ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectUserAlreadyExistsError, UserCannotCreateProjectUserError
from api.use_cases.organizations import CreateMyProjectUserCommand, CreateMyProjectUserUseCase, CreateMyProjectUserUseCaseSuccess

AUTHENTICATED_USER_ID = 7
PROJECT_ID = 3
USER_ID = 11


def _command(role: ProjectUserRole = ProjectUserRole.USER) -> CreateMyProjectUserCommand:
    return CreateMyProjectUserCommand(authenticated_user_id=AUTHENTICATED_USER_ID, project_id=PROJECT_ID, user_id=USER_ID, role=role)


def _project_user(role: ProjectUserRole) -> ProjectUser:
    return ProjectUser(project_id=PROJECT_ID, user_id=USER_ID, role=role, created=datetime(2030, 1, 1, tzinfo=UTC))


@pytest.fixture
def mock_project_user_repository():
    repository = create_autospec(ProjectUserRepository, instance=True, spec_set=True)
    repository.add_project_user.return_value = _project_user(ProjectUserRole.USER)
    return repository


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_create_my_project_user.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_user_repository, mock_project_authorization):
    return CreateMyProjectUserUseCase(project_user_repository=mock_project_user_repository, project_authorization=mock_project_authorization)


class TestCreateMyProjectUserUseCase:
    @pytest.mark.asyncio
    async def test_should_add_the_user_as_user_of_the_project_when_the_role_is_user(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Act
        result = await use_case.execute(_command(ProjectUserRole.USER))

        # Assert
        assert result == CreateMyProjectUserUseCaseSuccess(project_user=_project_user(ProjectUserRole.USER))
        mock_project_authorization.can_create_my_project_user.assert_awaited_once_with(user_id=AUTHENTICATED_USER_ID, project_id=PROJECT_ID)
        mock_project_user_repository.add_project_user.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID, role=ProjectUserRole.USER)
        mock_project_authorization.add_project_user.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)
        mock_project_authorization.add_project_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_add_the_user_as_admin_of_the_project_when_the_role_is_admin(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_user_repository.add_project_user.return_value = _project_user(ProjectUserRole.ADMIN)

        # Act
        result = await use_case.execute(_command(ProjectUserRole.ADMIN))

        # Assert
        assert result == CreateMyProjectUserUseCaseSuccess(project_user=_project_user(ProjectUserRole.ADMIN))
        mock_project_authorization.add_project_admin.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)
        mock_project_authorization.add_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_adding_when_the_user_cannot_add_users_to_the_project(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_create_my_project_user.return_value = False

        # Act
        result = await use_case.execute(_command())

        # Assert
        assert result == UserCannotCreateProjectUserError(user_id=AUTHENTICATED_USER_ID)
        mock_project_user_repository.add_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_the_error_without_writing_the_relation_when_the_user_is_already_in_the_project(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_user_repository.add_project_user.return_value = ProjectUserAlreadyExistsError(project_id=PROJECT_ID, user_id=USER_ID)

        # Act
        result = await use_case.execute(_command())

        # Assert
        assert result == ProjectUserAlreadyExistsError(project_id=PROJECT_ID, user_id=USER_ID)
        mock_project_authorization.add_project_user.assert_not_awaited()
        mock_project_authorization.add_project_admin.assert_not_awaited()
