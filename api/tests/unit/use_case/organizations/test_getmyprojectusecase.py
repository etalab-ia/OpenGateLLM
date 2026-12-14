from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.project import ProjectAuthorization, ProjectRepository
from api.domain.project.entities import Project
from api.domain.project.errors import ProjectNotFoundError, UserCannotReadProjectError
from api.use_cases.organizations import GetMyProjectCommand, GetMyProjectUseCase, GetMyProjectUseCaseSuccess


@pytest.fixture
def mock_project_repository():
    return create_autospec(ProjectRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_project_authorization():
    authorization = create_autospec(ProjectAuthorization, instance=True, spec_set=True)
    authorization.can_read_my_project.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_project_repository, mock_project_authorization):
    return GetMyProjectUseCase(project_repository=mock_project_repository, project_authorization=mock_project_authorization)


class TestGetMyProjectUseCase:
    @pytest.mark.asyncio
    async def test_should_return_the_project_when_the_user_can_read_it(self, use_case, mock_project_repository, mock_project_authorization):
        # Arrange
        project = Project(
            id=3,
            name="my-project",
            organization_id=42,
            default=False,
            created=datetime(2030, 1, 1, tzinfo=UTC),
            updated=datetime(2030, 1, 1, tzinfo=UTC),
        )
        mock_project_repository.get_project_by_id.return_value = project
        command = GetMyProjectCommand(authenticated_user_id=7, project_id=3)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == GetMyProjectUseCaseSuccess(project=project)
        mock_project_repository.get_project_by_id.assert_awaited_once_with(project_id=3)
        mock_project_authorization.can_read_my_project.assert_awaited_once_with(user_id=7, project_id=3)

    @pytest.mark.asyncio
    async def test_should_return_project_not_found_without_checking_access_when_the_project_is_unknown(
        self, use_case, mock_project_repository, mock_project_authorization
    ):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = ProjectNotFoundError(id=3)
        command = GetMyProjectCommand(authenticated_user_id=7, project_id=3)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == ProjectNotFoundError(id=3)
        mock_project_authorization.can_read_my_project.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_an_error_when_the_user_cannot_read_the_project(self, use_case, mock_project_repository, mock_project_authorization):
        # Arrange
        mock_project_repository.get_project_by_id.return_value = Project(
            id=3,
            name="my-project",
            organization_id=42,
            default=False,
            created=datetime(2030, 1, 1, tzinfo=UTC),
            updated=datetime(2030, 1, 1, tzinfo=UTC),
        )
        mock_project_authorization.can_read_my_project.return_value = False
        command = GetMyProjectCommand(authenticated_user_id=7, project_id=3)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UserCannotReadProjectError(user_id=7)
