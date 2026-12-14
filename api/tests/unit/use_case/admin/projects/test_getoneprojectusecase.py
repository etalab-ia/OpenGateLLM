from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectRepository
from api.domain.project.entities import Project
from api.domain.project.errors import ProjectNotFoundError, UserCannotReadProjectError
from api.use_cases.admin.projects import GetOneProjectCommand, GetOneProjectUseCase, GetOneProjectUseCaseSuccess

PROJECT = Project(
    id=3, name="my-project", organization_id=42, default=False, created=datetime(2030, 1, 1, tzinfo=UTC), updated=datetime(2030, 1, 1, tzinfo=UTC)
)


@pytest.fixture
def mock_project_repository():
    return create_autospec(ProjectRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_read_project.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_repository, mock_project_authorization):
    return GetOneProjectUseCase(project_repository=mock_project_repository, project_authorization=mock_project_authorization)


class TestGetOneProjectUseCase:
    @pytest.mark.asyncio
    async def test_should_return_the_project_when_the_user_can_read_projects(self, use_case, mock_project_repository, mock_project_authorization):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = PROJECT
        command = GetOneProjectCommand(authenticated_user_id=7, organization_id=42, project_id=3)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == GetOneProjectUseCaseSuccess(project=PROJECT)
        mock_project_authorization.can_read_project.assert_awaited_once_with(user_id=7)
        mock_project_repository.get_project_by_id.assert_awaited_once_with(project_id=3)

    @pytest.mark.asyncio
    async def test_should_return_an_error_without_reading_the_project_when_the_user_cannot_read_projects(
        self, use_case, mock_project_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_authorization.can_read_project.return_value = False
        command = GetOneProjectCommand(authenticated_user_id=7, organization_id=42, project_id=3)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UserCannotReadProjectError(user_id=7)
        mock_project_repository.get_project_by_id.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_when_the_project_is_unknown(self, use_case, mock_project_repository):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = ProjectNotFoundError(id=3)
        command = GetOneProjectCommand(authenticated_user_id=7, organization_id=42, project_id=3)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == ProjectNotFoundError(id=3)

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_when_the_project_belongs_to_another_organization(self, use_case, mock_project_repository):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = PROJECT
        command = GetOneProjectCommand(authenticated_user_id=7, organization_id=99, project_id=3)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == ProjectNotFoundError(id=3)
