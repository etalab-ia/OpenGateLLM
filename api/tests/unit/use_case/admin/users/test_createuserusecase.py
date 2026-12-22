from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.organization import OrganizationAuthorization
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.plan.errors import PlanNotFoundError
from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectUserAlreadyExistsError
from api.domain.role import RoleRepository
from api.domain.role.entities import PermissionType
from api.domain.role.errors import RoleNotFoundError
from api.domain.user import UserAuthorization, UserPasswordEncoder, UserRepository
from api.domain.user.entities import UserPriority
from api.domain.user.errors import UserAlreadyExistsError, UserCannotCreateUserError
from api.tests.unit.use_case.factories import RoleFactory, UserFactory
from api.use_cases.admin.users import CreateUserCommand, CreateUserUseCase, CreateUserUseCaseSuccess

DEFAULT_PROJECT_ID = 3


@pytest.fixture
def mock_user_repository():
    return create_autospec(UserRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_role_repository():
    repository = create_autospec(RoleRepository, instance=True, spec_set=True)
    repository.get_role_with_permissions_by_id.return_value = RoleFactory(id=10, permissions=[])
    return repository


@pytest.fixture
def mock_user_password_encoder():
    encoder = create_autospec(UserPasswordEncoder, instance=True, spec_set=True)
    encoder.encode_password.return_value = "encoded:s3cr3t"
    return encoder


@pytest.fixture
def mock_user_authorization():
    authorization = create_autospec(UserAuthorization, instance=True, spec_set=True)
    authorization.can_create_user.return_value = True
    return authorization


@pytest.fixture
def mock_organization_authorization():
    return create_autospec(OrganizationAuthorization, instance=True, spec_set=True)


@pytest.fixture
def mock_project_repository():
    repository = create_autospec(ProjectRepository, instance=True, spec_set=True)
    repository.get_default_project.return_value = Project(
        id=DEFAULT_PROJECT_ID,
        name="Default project",
        organization_id=5,
        default=True,
        created=datetime(2030, 1, 1, tzinfo=UTC),
        updated=datetime(2030, 1, 1, tzinfo=UTC),
    )
    return repository


@pytest.fixture
def mock_project_user_repository():
    repository = create_autospec(ProjectUserRepository, instance=True, spec_set=True)
    repository.add_project_user.side_effect = lambda project_id, user_id, role: ProjectUser(
        project_id=project_id, user_id=user_id, role=role, created=datetime(2030, 1, 1, tzinfo=UTC)
    )
    return repository


@pytest.fixture
def mock_project_authorization():
    return create_autospec(ProjectAuthorization, instance=True, spec_set=True)


@pytest.fixture
def use_case(
    mock_user_repository,
    mock_role_repository,
    mock_user_password_encoder,
    mock_user_authorization,
    mock_organization_authorization,
    mock_project_repository,
    mock_project_user_repository,
    mock_project_authorization,
):
    return CreateUserUseCase(
        user_repository=mock_user_repository,
        role_repository=mock_role_repository,
        user_password_encoder=mock_user_password_encoder,
        user_authorization=mock_user_authorization,
        organization_authorization=mock_organization_authorization,
        project_repository=mock_project_repository,
        project_user_repository=mock_project_user_repository,
        project_authorization=mock_project_authorization,
    )


@pytest.fixture
def default_command():
    return CreateUserCommand(
        authenticated_user_id=1,
        email="newuser@test.com",
        password="s3cr3t",
        role_id=10,
        plan_id=20,
        organization_id=5,
    )


class TestCreateUserUseCase:
    @pytest.mark.asyncio
    async def test_should_create_user_and_add_them_to_the_default_project_of_their_organization(
        self,
        use_case,
        mock_user_repository,
        mock_role_repository,
        mock_user_password_encoder,
        mock_user_authorization,
        mock_organization_authorization,
        mock_project_repository,
        mock_project_user_repository,
        mock_project_authorization,
    ):
        # Arrange
        command = CreateUserCommand(
            authenticated_user_id=1,
            email="newuser@test.com",
            password="s3cr3t",
            role_id=10,
            plan_id=20,
            name="New User",
            organization_id=5,
            priority=UserPriority(2),
        )
        user = UserFactory(
            id=42,
            email="newuser@test.com",
            name="New User",
            role_id=10,
            organization_id=5,
            priority=UserPriority(2),
        )
        mock_user_repository.create_user.return_value = user

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, CreateUserUseCaseSuccess)
        assert result.user.id == 42
        assert result.user.email == "newuser@test.com"

        mock_user_authorization.can_create_user.assert_awaited_once_with(user_id=1, organization_id=5)
        mock_role_repository.get_role_with_permissions_by_id.assert_awaited_once_with(role_id=10)
        mock_user_password_encoder.encode_password.assert_called_once_with(password="s3cr3t")
        mock_user_repository.create_user.assert_awaited_once_with(
            email="newuser@test.com",
            role_id=10,
            plan_id=20,
            name="New User",
            expires=None,
            organization_id=5,
            password="encoded:s3cr3t",
            priority=UserPriority(2),
        )
        mock_organization_authorization.add_organization_user.assert_awaited_once_with(organization_id=5, user_id=42)
        mock_project_repository.get_default_project.assert_awaited_once_with(organization_id=5)
        mock_project_user_repository.add_project_user.assert_awaited_once_with(project_id=DEFAULT_PROJECT_ID, user_id=42, role=ProjectUserRole.USER)
        mock_project_authorization.add_project_user.assert_awaited_once_with(project_id=DEFAULT_PROJECT_ID, user_id=42)
        mock_user_authorization.grant_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_user_cannot_create_user_error_without_reading_or_writing_when_the_user_is_not_allowed(
        self, use_case, mock_user_repository, mock_role_repository, mock_user_authorization, mock_organization_authorization, default_command
    ):
        # Arrange
        mock_user_authorization.can_create_user.return_value = False

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, UserCannotCreateUserError)
        assert result.user_id == 1
        mock_user_authorization.can_create_user.assert_awaited_once_with(user_id=1, organization_id=5)
        mock_role_repository.get_role_with_permissions_by_id.assert_not_awaited()
        mock_user_repository.create_user.assert_not_awaited()
        mock_organization_authorization.add_organization_user.assert_not_awaited()
        mock_user_authorization.grant_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_grant_the_platform_admin_to_the_user_when_the_role_is_admin(
        self, use_case, mock_user_repository, mock_role_repository, mock_user_authorization, mock_organization_authorization, default_command
    ):
        # Arrange
        mock_role_repository.get_role_with_permissions_by_id.return_value = RoleFactory(id=10, permissions=[PermissionType.ADMIN])
        mock_user_repository.create_user.return_value = UserFactory(id=42, role_id=10, organization_id=5)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, CreateUserUseCaseSuccess)
        mock_organization_authorization.add_organization_user.assert_awaited_once_with(organization_id=5, user_id=42)
        mock_user_authorization.grant_platform_admin.assert_awaited_once_with(user_id=42)

    @pytest.mark.asyncio
    async def test_should_return_role_not_found_error_without_creating_the_user_when_the_role_id_does_not_exist(
        self, use_case, mock_user_repository, mock_role_repository, mock_user_authorization, mock_organization_authorization, default_command
    ):
        # Arrange
        mock_role_repository.get_role_with_permissions_by_id.return_value = RoleNotFoundError(id=10)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, RoleNotFoundError)
        assert result.id == 10
        mock_user_repository.create_user.assert_not_awaited()
        mock_organization_authorization.add_organization_user.assert_not_awaited()
        mock_user_authorization.grant_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_user_already_exists_error_without_granting_the_platform_admin_when_a_user_has_the_same_email(
        self, use_case, mock_user_repository, mock_role_repository, mock_user_authorization, mock_organization_authorization, default_command
    ):
        # Arrange
        mock_role_repository.get_role_with_permissions_by_id.return_value = RoleFactory(id=10, permissions=[PermissionType.ADMIN])
        mock_user_repository.create_user.return_value = UserAlreadyExistsError(email="newuser@test.com")

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, UserAlreadyExistsError)
        assert result.email == "newuser@test.com"
        mock_organization_authorization.add_organization_user.assert_not_awaited()
        mock_user_authorization.grant_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_plan_not_found_error_without_adding_the_user_to_the_organization_when_the_plan_does_not_exist(
        self, use_case, mock_user_repository, mock_organization_authorization, default_command
    ):
        # Arrange
        mock_user_repository.create_user.return_value = PlanNotFoundError(id=20)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, PlanNotFoundError)
        assert result.id == 20
        mock_organization_authorization.add_organization_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_organization_not_found_error_when_the_organisation_does_not_exist(
        self, use_case, mock_user_repository, mock_organization_authorization, default_command
    ):
        # Arrange
        mock_user_repository.create_user.return_value = OrganizationNotFoundError(id=5)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, OrganizationNotFoundError)
        assert result.id == 5
        mock_organization_authorization.add_organization_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_project_user_already_exists_error_without_writing_any_relation_when_the_user_is_already_in_the_default_project(
        self,
        use_case,
        mock_user_repository,
        mock_role_repository,
        mock_user_authorization,
        mock_organization_authorization,
        mock_project_user_repository,
        mock_project_authorization,
        default_command,
    ):
        # Arrange
        mock_role_repository.get_role_with_permissions_by_id.return_value = RoleFactory(id=10, permissions=[PermissionType.ADMIN])
        mock_user_repository.create_user.return_value = UserFactory(id=42, role_id=10, organization_id=5)
        mock_project_user_repository.add_project_user.side_effect = None
        mock_project_user_repository.add_project_user.return_value = ProjectUserAlreadyExistsError(project_id=DEFAULT_PROJECT_ID, user_id=42)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert result == ProjectUserAlreadyExistsError(project_id=DEFAULT_PROJECT_ID, user_id=42)
        mock_organization_authorization.add_organization_user.assert_not_awaited()
        mock_project_authorization.add_project_user.assert_not_awaited()
        mock_user_authorization.grant_platform_admin.assert_not_awaited()
