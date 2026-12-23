from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectIsDefaultError, ProjectNotFoundError, UserCannotDeleteProjectError
from api.use_cases.admin.projects import DeleteProjectCommand, DeleteProjectUseCase, DeleteProjectUseCaseSuccess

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
PROJECT_USERS = [
    ProjectUser(project_id=PROJECT_ID, user_id=11, role=ProjectUserRole.ADMIN, created=datetime(2030, 1, 1, tzinfo=UTC)),
    ProjectUser(project_id=PROJECT_ID, user_id=12, role=ProjectUserRole.USER, created=datetime(2030, 1, 1, tzinfo=UTC)),
]
COMMAND = DeleteProjectCommand(authenticated_user_id=AUTHENTICATED_USER_ID, organization_id=ORGANIZATION_ID, project_id=PROJECT_ID)


@pytest.fixture
def mock_project_repository():
    repository = create_autospec(ProjectRepository, instance=True, spec_set=True)
    repository.get_project_by_id.return_value = PROJECT
    repository.delete_project.return_value = PROJECT
    return repository


@pytest.fixture
def mock_project_user_repository():
    repository = create_autospec(ProjectUserRepository, instance=True, spec_set=True)
    repository.delete_project_users.return_value = PROJECT_USERS
    return repository


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_delete_project.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_repository, mock_project_user_repository, mock_project_authorization):
    return DeleteProjectUseCase(
        project_repository=mock_project_repository,
        project_user_repository=mock_project_user_repository,
        project_authorization=mock_project_authorization,
    )


class TestDeleteProjectUseCase:
    @pytest.mark.asyncio
    async def test_should_delete_the_project_and_unregister_it_when_the_user_can_delete_projects(
        self, use_case, mock_project_repository, mock_project_user_repository, mock_project_authorization
    ):
        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == DeleteProjectUseCaseSuccess(project=PROJECT)
        mock_project_authorization.can_delete_project.assert_awaited_once_with(user_id=AUTHENTICATED_USER_ID)
        mock_project_repository.delete_project.assert_awaited_once_with(project_id=PROJECT_ID)
        mock_project_user_repository.delete_project_users.assert_awaited_once_with(project_id=PROJECT_ID)
        mock_project_authorization.remove_project_admin.assert_awaited_once_with(project_id=PROJECT_ID, user_id=11)
        mock_project_authorization.remove_project_user.assert_awaited_once_with(project_id=PROJECT_ID, user_id=12)
        mock_project_authorization.unregister_project.assert_awaited_once_with(project_id=PROJECT_ID, organization_id=ORGANIZATION_ID)

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_reading_the_project_when_the_user_cannot_delete_projects(
        self, use_case, mock_project_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_delete_project.return_value = False

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == UserCannotDeleteProjectError(user_id=AUTHENTICATED_USER_ID)
        mock_project_repository.get_project_by_id.assert_not_awaited()
        mock_project_repository.delete_project.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_without_deleting_when_the_project_is_unknown(
        self, use_case, mock_project_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = ProjectNotFoundError(id=PROJECT_ID)

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
        mock_project_repository.delete_project.assert_not_awaited()
        mock_project_authorization.unregister_project.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_without_deleting_when_the_project_belongs_to_another_organization(
        self, use_case, mock_project_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = PROJECT.model_copy(update={"organization_id": ORGANIZATION_ID + 1})

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
        mock_project_repository.delete_project.assert_not_awaited()
        mock_project_authorization.unregister_project.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_deleting_when_the_project_is_the_default_one(
        self, use_case, mock_project_repository, mock_project_user_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = PROJECT.model_copy(update={"default": True})

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == ProjectIsDefaultError(id=PROJECT_ID)
        mock_project_repository.delete_project.assert_not_awaited()
        mock_project_authorization.unregister_project.assert_not_awaited()
        mock_project_user_repository.delete_project_users.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_without_unregistering_when_the_project_is_deleted_after_the_read(
        self, use_case, mock_project_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_repository.delete_project.return_value = ProjectNotFoundError(id=PROJECT_ID)

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
        mock_project_authorization.unregister_project.assert_not_awaited()
        mock_project_authorization.remove_project_admin.assert_not_awaited()
