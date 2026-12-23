from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectRepository
from api.domain.project.entities import Project
from api.domain.project.errors import ProjectNotFoundError, UserCannotUpdateProjectError
from api.use_cases.organizations import UpdateMyProjectCommand, UpdateMyProjectUseCase, UpdateMyProjectUseCaseSuccess

AUTHENTICATED_USER_ID = 7
PROJECT_ID = 3
PROJECT = Project(
    id=PROJECT_ID,
    name="my-project",
    organization_id=42,
    default=False,
    created=datetime(2030, 1, 1, tzinfo=UTC),
    updated=datetime(2030, 1, 1, tzinfo=UTC),
)
RENAMED_PROJECT = PROJECT.with_name("renamed")
COMMAND = UpdateMyProjectCommand(authenticated_user_id=AUTHENTICATED_USER_ID, project_id=PROJECT_ID, name="renamed")


@pytest.fixture
def mock_project_repository():
    repository = create_autospec(ProjectRepository, instance=True, spec_set=True)
    repository.get_project_by_id.return_value = PROJECT
    repository.update_project.return_value = RENAMED_PROJECT
    return repository


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_update_my_project.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_repository, mock_project_authorization):
    return UpdateMyProjectUseCase(project_repository=mock_project_repository, project_authorization=mock_project_authorization)


class TestUpdateMyProjectUseCase:
    @pytest.mark.asyncio
    async def test_should_rename_the_project_when_the_user_can_update_it(self, use_case, mock_project_repository, mock_project_authorization):
        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == UpdateMyProjectUseCaseSuccess(project=RENAMED_PROJECT)
        mock_project_authorization.can_update_my_project.assert_awaited_once_with(user_id=AUTHENTICATED_USER_ID, project_id=PROJECT_ID)
        mock_project_repository.update_project.assert_awaited_once_with(project=RENAMED_PROJECT)

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_reading_the_project_when_the_user_cannot_update_it(
        self, use_case, mock_project_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_update_my_project.return_value = False

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == UserCannotUpdateProjectError(user_id=AUTHENTICATED_USER_ID)
        mock_project_repository.get_project_by_id.assert_not_awaited()
        mock_project_repository.update_project.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_without_updating_when_the_project_is_unknown(self, use_case, mock_project_repository):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = ProjectNotFoundError(id=PROJECT_ID)

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
        mock_project_repository.update_project.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_when_the_project_is_deleted_after_the_read(self, use_case, mock_project_repository):
        # Arrange
        mock_project_repository.update_project.return_value = ProjectNotFoundError(id=PROJECT_ID)

        # Act
        result = await use_case.execute(COMMAND)

        # Assert
        assert result == ProjectNotFoundError(id=PROJECT_ID)
