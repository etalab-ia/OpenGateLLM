from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectUserRepository
from api.domain.project.entities import ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectUserNotFoundError, UserCannotUpdateProjectUserError
from api.use_cases.organizations import UpdateMyProjectUserCommand, UpdateMyProjectUserUseCase, UpdateMyProjectUserUseCaseSuccess

AUTHENTICATED_USER_ID = 7
PROJECT_ID = 3
USER_ID = 11


def _command(role: ProjectUserRole) -> UpdateMyProjectUserCommand:
    return UpdateMyProjectUserCommand(authenticated_user_id=AUTHENTICATED_USER_ID, project_id=PROJECT_ID, user_id=USER_ID, role=role)


def _project_user(role: ProjectUserRole) -> ProjectUser:
    return ProjectUser(project_id=PROJECT_ID, user_id=USER_ID, role=role, created=datetime(2030, 1, 1, tzinfo=UTC))


@pytest.fixture
def mock_project_user_repository():
    repository = create_autospec(ProjectUserRepository, instance=True, spec_set=True)
    repository.get_project_user.return_value = _project_user(ProjectUserRole.USER)
    repository.update_project_user.return_value = _project_user(ProjectUserRole.ADMIN)
    return repository


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_update_my_project_user.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_user_repository, mock_project_authorization):
    return UpdateMyProjectUserUseCase(project_user_repository=mock_project_user_repository, project_authorization=mock_project_authorization)


class TestUpdateMyProjectUserUseCase:
    @pytest.mark.asyncio
    async def test_should_make_the_user_admin_in_postgres_and_openfga_when_promoting_a_user(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Act
        result = await use_case.execute(_command(ProjectUserRole.ADMIN))

        # Assert
        assert result == UpdateMyProjectUserUseCaseSuccess(project_user=_project_user(ProjectUserRole.ADMIN))
        mock_project_user_repository.update_project_user.assert_awaited_once_with(project_user=_project_user(ProjectUserRole.ADMIN))
        mock_project_authorization.remove_project_user.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)
        mock_project_authorization.add_project_admin.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)

    @pytest.mark.asyncio
    async def test_should_make_the_user_user_in_postgres_and_openfga_when_demoting_an_admin(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_user_repository.get_project_user.return_value = _project_user(ProjectUserRole.ADMIN)
        mock_project_user_repository.update_project_user.return_value = _project_user(ProjectUserRole.USER)

        # Act
        result = await use_case.execute(_command(ProjectUserRole.USER))

        # Assert
        assert result == UpdateMyProjectUserUseCaseSuccess(project_user=_project_user(ProjectUserRole.USER))
        mock_project_authorization.remove_project_admin.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)
        mock_project_authorization.add_project_user.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)

    @pytest.mark.asyncio
    async def test_should_write_nothing_when_the_role_is_unchanged(self, use_case, mock_project_user_repository, mock_project_authorization):
        # Act
        result = await use_case.execute(_command(ProjectUserRole.USER))

        # Assert
        assert result == UpdateMyProjectUserUseCaseSuccess(project_user=_project_user(ProjectUserRole.USER))
        mock_project_user_repository.update_project_user.assert_not_awaited()
        mock_project_authorization.add_project_user.assert_not_awaited()
        mock_project_authorization.remove_project_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_updating_when_the_user_cannot_update_project_users(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_update_my_project_user.return_value = False

        # Act
        result = await use_case.execute(_command(ProjectUserRole.ADMIN))

        # Assert
        assert result == UserCannotUpdateProjectUserError(user_id=AUTHENTICATED_USER_ID)
        mock_project_user_repository.get_project_user.assert_not_awaited()
        mock_project_user_repository.update_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_user_not_found_without_updating_when_the_user_is_not_in_the_project(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_user_repository.get_project_user.return_value = ProjectUserNotFoundError(project_id=PROJECT_ID, user_id=USER_ID)

        # Act
        result = await use_case.execute(_command(ProjectUserRole.ADMIN))

        # Assert
        assert result == ProjectUserNotFoundError(project_id=PROJECT_ID, user_id=USER_ID)
        mock_project_user_repository.update_project_user.assert_not_awaited()
        mock_project_authorization.add_project_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_user_not_found_without_writing_the_relation_when_the_user_leaves_after_the_read(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_user_repository.update_project_user.return_value = ProjectUserNotFoundError(project_id=PROJECT_ID, user_id=USER_ID)

        # Act
        result = await use_case.execute(_command(ProjectUserRole.ADMIN))

        # Assert
        assert result == ProjectUserNotFoundError(project_id=PROJECT_ID, user_id=USER_ID)
        mock_project_authorization.add_project_admin.assert_not_awaited()
