from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUser, ProjectUserRole
from api.domain.project.errors import (
    ProjectNotFoundError,
    ProjectUserAlreadyExistsError,
    UserCannotCreateProjectUserError,
    UserNotInProjectOrganizationError,
)
from api.domain.user import UserRepository
from api.domain.user.errors import UserNotFoundError
from api.tests.unit.use_case.factories import UserFactory
from api.use_cases.admin.projects import CreateProjectUserCommand, CreateProjectUserUseCase, CreateProjectUserUseCaseSuccess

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


def _command(role: ProjectUserRole = ProjectUserRole.USER) -> CreateProjectUserCommand:
    return CreateProjectUserCommand(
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
    repository.add_project_user.return_value = _project_user(ProjectUserRole.USER)
    return repository


@pytest.fixture
def mock_user_repository():
    repository = create_autospec(UserRepository, instance=True, spec_set=True)
    repository.get_user_by_id.return_value = UserFactory(id=USER_ID, organization_id=ORGANIZATION_ID)
    return repository


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_create_project_user.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_repository, mock_project_user_repository, mock_user_repository, mock_project_authorization):
    return CreateProjectUserUseCase(
        project_repository=mock_project_repository,
        project_user_repository=mock_project_user_repository,
        user_repository=mock_user_repository,
        project_authorization=mock_project_authorization,
    )


class TestCreateProjectUserUseCase:
    @pytest.mark.asyncio
    async def test_should_add_the_user_as_user_of_the_project_when_the_role_is_user(
        self, use_case, mock_project_user_repository, mock_project_authorization
    ):
        # Act
        result = await use_case.execute(_command(ProjectUserRole.USER))

        # Assert
        assert result == CreateProjectUserUseCaseSuccess(project_user=_project_user(ProjectUserRole.USER))
        mock_project_authorization.can_create_project_user.assert_awaited_once_with(user_id=AUTHENTICATED_USER_ID)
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
        assert result == CreateProjectUserUseCaseSuccess(project_user=_project_user(ProjectUserRole.ADMIN))
        mock_project_authorization.add_project_admin.assert_awaited_once_with(project_id=PROJECT_ID, user_id=USER_ID)
        mock_project_authorization.add_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_reading_the_project_when_the_user_cannot_add_project_users(
        self, use_case, mock_project_repository, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_create_project_user.return_value = False

        # Act
        result = await use_case.execute(_command())

        # Assert
        assert result == UserCannotCreateProjectUserError(user_id=AUTHENTICATED_USER_ID)
        mock_project_repository.get_project_by_id.assert_not_awaited()
        mock_project_user_repository.add_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_without_adding_when_the_project_is_unknown(
        self, use_case, mock_project_repository, mock_project_user_repository
    ):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = ProjectNotFoundError(id=PROJECT_ID)

        # Act
        result = await use_case.execute(_command())

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
        mock_project_user_repository.add_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_without_adding_when_the_project_belongs_to_another_organization(
        self, use_case, mock_project_repository, mock_project_user_repository
    ):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = PROJECT.model_copy(update={"organization_id": ORGANIZATION_ID + 1})

        # Act
        result = await use_case.execute(_command())

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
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

    @pytest.mark.asyncio
    async def test_should_return_user_not_found_without_adding_when_the_user_is_unknown(
        self, use_case, mock_user_repository, mock_project_user_repository
    ):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = UserNotFoundError(id=USER_ID)

        # Act
        result = await use_case.execute(_command())

        # Assert
        assert result == UserNotFoundError(id=USER_ID)
        mock_project_user_repository.add_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_adding_when_the_user_belongs_to_another_organization(
        self, use_case, mock_user_repository, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = UserFactory(id=USER_ID, organization_id=ORGANIZATION_ID + 1)

        # Act
        result = await use_case.execute(_command())

        # Assert
        assert result == UserNotInProjectOrganizationError(user_id=USER_ID, project_id=PROJECT_ID)
        mock_project_user_repository.add_project_user.assert_not_awaited()
        mock_project_authorization.add_project_user.assert_not_awaited()
