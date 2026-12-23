from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectUserRepository
from api.domain.project.entities import ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectUserNotFoundError, UserCannotDeleteProjectUserError
from api.use_cases.organizations import DeleteMyProjectUserCommand, DeleteMyProjectUserUseCase, DeleteMyProjectUserUseCaseSuccess

AUTHENTICATED_USER_ID = 7
PROJECT_ID = 3
USER_ID = 11


def _command() -> DeleteMyProjectUserCommand:
    return DeleteMyProjectUserCommand(authenticated_user_id=AUTHENTICATED_USER_ID, project_id=PROJECT_ID, user_id=USER_ID)


def _project_user(role: ProjectUserRole) -> ProjectUser:
    return ProjectUser(project_id=PROJECT_ID, user_id=USER_ID, role=role, created=datetime(2030, 1, 1, tzinfo=UTC))


@pytest.fixture
def mock_project_user_repository():
    repository = create_autospec(ProjectUserRepository, instance=True, spec_set=True)
    repository.delete_project_user.return_value = _project_user(ProjectUserRole.USER)
    return repository


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_delete_my_project_user.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_user_repository, mock_project_authorization):
    return DeleteMyProjectUserUseCase(project_user_repository=mock_project_user_repository, project_authorization=mock_project_authorization)


class TestDeleteMyProjectUserUseCase:
    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "role,removed_relation", [(ProjectUserRole.ADMIN, "remove_project_admin"), (ProjectUserRole.USER, "remove_project_user")]
    )
    async def test_should_remove_the_user_from_postgres_and_openfga_when_the_requester_is_allowed(
        self, use_case, mock_project_user_repository, mock_project_authorization, role, removed_relation
    ):
        # Arrange
        mock_project_user_repository.delete_project_user.return_value = _project_user(role)

        # Act
        result = await use_case.execute(_command())

        # Assert
        assert result == DeleteMyProjectUserUseCaseSuccess(project_user=_project_user(role))
        mock_project_user_repository.delete_project_user.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)
        getattr(mock_project_authorization, removed_relation).assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_removing_when_the_user_cannot_delete_project_users(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_delete_my_project_user.return_value = False

        # Act
        result = await use_case.execute(_command())

        # Assert
        assert result == UserCannotDeleteProjectUserError(user_id=AUTHENTICATED_USER_ID)
        mock_project_user_repository.delete_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_user_not_found_without_touching_openfga_when_the_user_is_not_in_the_project(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_user_repository.delete_project_user.return_value = ProjectUserNotFoundError(project_id=PROJECT_ID, user_id=USER_ID)

        # Act
        result = await use_case.execute(_command())

        # Assert
        assert result == ProjectUserNotFoundError(project_id=PROJECT_ID, user_id=USER_ID)
        mock_project_authorization.remove_project_admin.assert_not_awaited()
        mock_project_authorization.remove_project_user.assert_not_awaited()
