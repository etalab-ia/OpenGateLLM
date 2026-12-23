from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserNotFoundError, UserCannotUpdateProjectUserError
from api.use_cases.admin.projects import UpdateProjectUserCommand, UpdateProjectUserUseCase, UpdateProjectUserUseCaseSuccess

AUTHENTICATED_USER_ID = 7
ORGANIZATION_ID = 42
PROJECT_ID = 3
USER_ID = 11
PROJECT = Project(
    id=PROJECT_ID,
    name="my-project",
    organization_id=ORGANIZATION_ID,
    default=False,
    created=datetime(2030, 1, 1, tzinfo=UTC),
    updated=datetime(2030, 1, 1, tzinfo=UTC),
)


def _command(role: ProjectUserRole) -> UpdateProjectUserCommand:
    return UpdateProjectUserCommand(
        authenticated_user_id=AUTHENTICATED_USER_ID, organization_id=ORGANIZATION_ID, project_id=PROJECT_ID, user_id=USER_ID, role=role
    )


def _project_user(role: ProjectUserRole) -> ProjectUser:
    return ProjectUser(project_id=PROJECT_ID, user_id=USER_ID, role=role, created=datetime(2030, 1, 1, tzinfo=UTC))


@pytest.fixture
def mock_project_repository():
    repository = create_autospec(ProjectRepository, instance=True, spec_set=True)
    repository.get_project_by_id.return_value = PROJECT
    return repository


@pytest.fixture
def mock_project_user_repository():
    repository = create_autospec(ProjectUserRepository, instance=True, spec_set=True)
    repository.get_project_user.return_value = _project_user(ProjectUserRole.USER)
    repository.update_project_user.return_value = _project_user(ProjectUserRole.ADMIN)
    return repository


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_update_project_user.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_repository, mock_project_user_repository, mock_project_authorization):
    return UpdateProjectUserUseCase(
        project_repository=mock_project_repository,
        project_user_repository=mock_project_user_repository,
        project_authorization=mock_project_authorization,
    )


class TestUpdateProjectUserUseCase:
    @pytest.mark.asyncio
    async def test_should_make_the_user_admin_in_postgres_and_openfga_when_promoting_a_user(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Act
        result = await use_case.execute(_command(ProjectUserRole.ADMIN))

        # Assert
        assert result == UpdateProjectUserUseCaseSuccess(project_user=_project_user(ProjectUserRole.ADMIN))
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
        assert result == UpdateProjectUserUseCaseSuccess(project_user=_project_user(ProjectUserRole.USER))
        mock_project_authorization.remove_project_admin.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)
        mock_project_authorization.add_project_user.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)

    @pytest.mark.asyncio
    async def test_should_write_nothing_when_the_role_is_unchanged(self, use_case, mock_project_user_repository, mock_project_authorization):
        # Act
        result = await use_case.execute(_command(ProjectUserRole.USER))

        # Assert
        assert result == UpdateProjectUserUseCaseSuccess(project_user=_project_user(ProjectUserRole.USER))
        mock_project_user_repository.update_project_user.assert_not_awaited()
        mock_project_authorization.add_project_user.assert_not_awaited()
        mock_project_authorization.remove_project_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_updating_when_the_user_cannot_update_project_users(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_update_project_user.return_value = False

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

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_without_reading_the_user_when_the_project_is_unknown(
        self, use_case, mock_project_repository, mock_project_user_repository
    ):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = ProjectNotFoundError(id=PROJECT_ID)

        # Act
        result = await use_case.execute(_command(ProjectUserRole.ADMIN))

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
        mock_project_user_repository.get_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_without_reading_the_user_when_the_project_belongs_to_another_organization(
        self, use_case, mock_project_repository, mock_project_user_repository
    ):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = PROJECT.model_copy(update={"organization_id": ORGANIZATION_ID + 1})

        # Act
        result = await use_case.execute(_command(ProjectUserRole.ADMIN))

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
        mock_project_user_repository.get_project_user.assert_not_awaited()
