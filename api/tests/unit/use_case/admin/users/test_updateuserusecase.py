from datetime import UTC, datetime
from unittest.mock import create_autospec

from pydantic import SecretStr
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
from api.domain.user.errors import IncorrectCurrentPasswordError, UserAlreadyExistsError, UserCannotUpdateUserError, UserNotFoundError
from api.tests.unit.use_case.factories import RoleFactory, UserFactory
from api.use_cases.admin.users import UpdateUserCommand, UpdateUserUseCase, UpdateUserUseCaseSuccess

NEW_DEFAULT_PROJECT_ID = 3


@pytest.fixture
def mock_user_repository():
    return create_autospec(UserRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_role_repository():
    repository = create_autospec(RoleRepository, instance=True, spec_set=True)
    repository.get_role_with_permissions_by_id.side_effect = lambda role_id: RoleFactory(id=role_id, permissions=[])
    return repository


@pytest.fixture
def mock_user_password_encoder():
    encoder = create_autospec(UserPasswordEncoder, instance=True, spec_set=True)
    encoder.encode_password.side_effect = lambda password: f"encoded-{password}"
    encoder.validate_password.return_value = True
    return encoder


@pytest.fixture
def mock_user_authorization():
    authorization = create_autospec(UserAuthorization, instance=True, spec_set=True)
    authorization.can_update_user.return_value = True
    return authorization


@pytest.fixture
def mock_organization_authorization():
    return create_autospec(OrganizationAuthorization, instance=True, spec_set=True)


@pytest.fixture
def mock_project_repository():
    repository = create_autospec(ProjectRepository, instance=True, spec_set=True)
    repository.get_default_project.side_effect = lambda organization_id: Project(
        id=NEW_DEFAULT_PROJECT_ID,
        name="Default project",
        organization_id=organization_id,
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
    repository.remove_user_from_organization_projects.return_value = []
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
    return UpdateUserUseCase(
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
def sample_user():
    return UserFactory(id=42, role_id=2, organization_id=7, expires=None, priority=UserPriority(1))


def full_command(user, **overrides) -> UpdateUserCommand:
    """Command replacing every persisted field with the current user values, unless overridden."""
    command = UpdateUserCommand(
        authenticated_user_id=1,
        user_id=user.id,
        email=user.email,
        name=user.name,
        role_id=user.role_id,
        plan_id=user.plan_id,
        organization_id=user.organization_id,
        expires=user.expires,
        priority=user.priority,
    )
    for field, value in overrides.items():
        setattr(command, field, value)
    return command


class TestUpdateUserUseCase:
    @pytest.mark.asyncio
    async def test_should_return_updated_user_when_user_exists(self, use_case, mock_user_repository, sample_user):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.side_effect = lambda user: user

        # Act
        result = await use_case.execute(full_command(sample_user, email="new@example.com", role_id=3))

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        assert result.user.email == "new@example.com"
        assert result.user.role_id == 3
        mock_user_repository.get_user_by_id.assert_called_once_with(user_id=sample_user.id)
        mock_user_repository.update_user.assert_called_once()

    @pytest.mark.asyncio
    async def test_should_not_touch_platform_admin_when_only_the_plan_changes(
        self, use_case, mock_user_repository, mock_role_repository, mock_user_authorization, sample_user
    ):
        # Arrange
        mock_role_repository.get_role_with_permissions_by_id.side_effect = lambda role_id: RoleFactory(id=role_id, permissions=[PermissionType.ADMIN])
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.side_effect = lambda user: user

        # Act
        result = await use_case.execute(full_command(sample_user, plan_id=sample_user.plan_id + 1))

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        assert result.user.plan_id == sample_user.plan_id + 1
        mock_user_authorization.grant_platform_admin.assert_not_awaited()
        mock_user_authorization.revoke_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_clear_nullable_fields_when_command_fields_are_none(self, use_case, mock_user_repository, sample_user):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.side_effect = lambda user: user

        # Act
        result = await use_case.execute(full_command(sample_user, name=None, expires=None))

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        assert result.user.name is None
        assert result.user.expires is None
        # The other persisted fields keep the values sent by the command.
        assert result.user.email == sample_user.email
        assert result.user.role_id == sample_user.role_id
        assert result.user.organization_id == sample_user.organization_id
        assert result.user.priority == sample_user.priority
        assert result.user.password == sample_user.password

    @pytest.mark.asyncio
    async def test_should_replace_every_persisted_field_with_the_command_values(self, use_case, mock_user_repository, sample_user):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.side_effect = lambda user: user

        # Act
        result = await use_case.execute(
            full_command(
                sample_user,
                email="new@example.com",
                name="New Name",
                role_id=3,
                plan_id=4,
                organization_id=8,
                expires=datetime(2030, 1, 1, tzinfo=UTC),
                priority=UserPriority(3),
            )
        )

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        assert result.user.email == "new@example.com"
        assert result.user.name == "New Name"
        assert result.user.role_id == 3
        assert result.user.plan_id == 4
        assert result.user.organization_id == 8
        assert result.user.expires == datetime(2030, 1, 1, tzinfo=UTC)
        assert result.user.priority == UserPriority(3)

    @pytest.mark.asyncio
    async def test_should_move_the_user_to_the_new_organization_and_its_default_project_when_the_organization_changes(
        self,
        use_case,
        mock_user_repository,
        mock_organization_authorization,
        mock_project_repository,
        mock_project_user_repository,
        mock_project_authorization,
        sample_user,
    ):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user  # organization_id=7
        mock_user_repository.update_user.side_effect = lambda user: user
        mock_project_user_repository.remove_user_from_organization_projects.return_value = [
            ProjectUser(project_id=10, user_id=sample_user.id, role=ProjectUserRole.ADMIN, created=datetime(2030, 1, 1, tzinfo=UTC)),
            ProjectUser(project_id=11, user_id=sample_user.id, role=ProjectUserRole.USER, created=datetime(2030, 1, 1, tzinfo=UTC)),
        ]

        # Act
        result = await use_case.execute(full_command(sample_user, organization_id=8))

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        mock_project_user_repository.remove_user_from_organization_projects.assert_awaited_once_with(user_id=sample_user.id, organization_id=7)
        mock_project_authorization.remove_project_admin.assert_awaited_once_with(project_id=10, user_id=sample_user.id)
        mock_project_authorization.remove_project_user.assert_awaited_once_with(project_id=11, user_id=sample_user.id)
        mock_organization_authorization.remove_organization_user.assert_awaited_once_with(organization_id=7, user_id=sample_user.id)
        mock_organization_authorization.add_organization_user.assert_awaited_once_with(organization_id=8, user_id=sample_user.id)
        mock_project_repository.get_default_project.assert_awaited_once_with(organization_id=8)
        mock_project_user_repository.add_project_user.assert_awaited_once_with(
            project_id=NEW_DEFAULT_PROJECT_ID, user_id=sample_user.id, role=ProjectUserRole.USER
        )
        mock_project_authorization.add_project_user.assert_awaited_once_with(project_id=NEW_DEFAULT_PROJECT_ID, user_id=sample_user.id)

    @pytest.mark.asyncio
    async def test_should_return_project_user_already_exists_error_without_writing_any_relation_when_the_user_is_already_in_the_new_default_project(
        self, use_case, mock_user_repository, mock_organization_authorization, mock_project_user_repository, mock_project_authorization, sample_user
    ):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user  # organization_id=7
        mock_user_repository.update_user.side_effect = lambda user: user
        mock_project_user_repository.add_project_user.side_effect = None
        mock_project_user_repository.add_project_user.return_value = ProjectUserAlreadyExistsError(
            project_id=NEW_DEFAULT_PROJECT_ID, user_id=sample_user.id
        )

        # Act
        result = await use_case.execute(full_command(sample_user, organization_id=8))

        # Assert
        assert result == ProjectUserAlreadyExistsError(project_id=NEW_DEFAULT_PROJECT_ID, user_id=sample_user.id)
        mock_organization_authorization.remove_organization_user.assert_not_awaited()
        mock_organization_authorization.add_organization_user.assert_not_awaited()
        mock_project_authorization.remove_project_user.assert_not_awaited()
        mock_project_authorization.add_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_keep_the_organization_and_projects_when_the_organization_does_not_change(
        self,
        use_case,
        mock_user_repository,
        mock_organization_authorization,
        mock_project_user_repository,
        mock_project_authorization,
        sample_user,
    ):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.side_effect = lambda user: user

        # Act
        result = await use_case.execute(full_command(sample_user, email="new@example.com"))

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        mock_organization_authorization.remove_organization_user.assert_not_awaited()
        mock_organization_authorization.add_organization_user.assert_not_awaited()
        mock_project_user_repository.remove_user_from_organization_projects.assert_not_awaited()
        mock_project_user_repository.add_project_user.assert_not_awaited()
        mock_project_authorization.add_project_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_keep_current_password_when_no_new_password(self, use_case, mock_user_repository, mock_user_password_encoder, sample_user):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user.model_copy(update={"password": SecretStr("encoded-old")})
        mock_user_repository.update_user.side_effect = lambda user: user

        # Act
        result = await use_case.execute(full_command(sample_user, current_password="old"))

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        assert result.user.password == SecretStr("encoded-old")
        mock_user_password_encoder.encode_password.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_encode_new_password_without_verification_when_no_current_password(
        self, use_case, mock_user_repository, mock_user_password_encoder, sample_user
    ):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.side_effect = lambda user: user

        # Act
        result = await use_case.execute(full_command(sample_user, new_password="secret"))

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        assert result.user.password == SecretStr("encoded-secret")
        mock_user_password_encoder.encode_password.assert_called_once_with(password="secret")
        mock_user_password_encoder.validate_password.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_encode_new_password_when_current_password_is_correct(
        self, use_case, mock_user_repository, mock_user_password_encoder, sample_user
    ):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user.model_copy(update={"password": SecretStr("encoded-old")})
        mock_user_repository.update_user.side_effect = lambda user: user
        mock_user_password_encoder.validate_password.return_value = True

        # Act
        result = await use_case.execute(full_command(sample_user, current_password="old", new_password="secret"))

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        assert result.user.password == SecretStr("encoded-secret")
        mock_user_password_encoder.validate_password.assert_called_once_with(password="old", encoded_password="encoded-old")

    @pytest.mark.asyncio
    async def test_should_return_user_cannot_update_user_error_without_reading_when_the_user_is_not_allowed(
        self, use_case, mock_user_repository, mock_user_authorization, mock_organization_authorization, sample_user
    ):
        # Arrange
        mock_user_authorization.can_update_user.return_value = False

        # Act
        result = await use_case.execute(full_command(sample_user))

        # Assert
        assert isinstance(result, UserCannotUpdateUserError)
        assert result.user_id == 1
        mock_user_authorization.can_update_user.assert_awaited_once_with(user_id=1, target_user_id=sample_user.id)
        mock_user_repository.get_user_by_id.assert_not_awaited()
        mock_user_repository.update_user.assert_not_awaited()
        mock_organization_authorization.add_organization_user.assert_not_awaited()
        mock_organization_authorization.remove_organization_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_user_not_found_error_when_user_does_not_exist(self, use_case, mock_user_repository):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = UserNotFoundError(id=99)

        # Act
        result = await use_case.execute(full_command(UserFactory(id=99), email="new@example.com"))

        # Assert
        assert isinstance(result, UserNotFoundError)
        assert result.id == 99
        mock_user_repository.update_user.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_incorrect_current_password_error_when_current_password_is_wrong(
        self, use_case, mock_user_repository, mock_user_password_encoder, sample_user
    ):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user.model_copy(update={"password": SecretStr("encoded-old")})
        mock_user_password_encoder.validate_password.return_value = False

        # Act
        result = await use_case.execute(full_command(sample_user, current_password="wrong", new_password="secret"))

        # Assert
        assert isinstance(result, IncorrectCurrentPasswordError)
        assert result.user_id == sample_user.id
        mock_user_repository.update_user.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_incorrect_current_password_error_when_user_has_no_password(
        self, use_case, mock_user_repository, mock_user_password_encoder, sample_user
    ):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user.model_copy(update={"password": None})

        # Act
        result = await use_case.execute(full_command(sample_user, current_password="old", new_password="secret"))

        # Assert
        assert isinstance(result, IncorrectCurrentPasswordError)
        mock_user_password_encoder.validate_password.assert_not_called()
        mock_user_repository.update_user.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_role_not_found_error_when_repository_reports_unknown_role(self, use_case, mock_user_repository, sample_user):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.return_value = RoleNotFoundError(id=3)

        # Act
        result = await use_case.execute(full_command(sample_user, role_id=3))

        # Assert
        assert isinstance(result, RoleNotFoundError)
        assert result.id == 3

    @pytest.mark.asyncio
    async def test_should_return_plan_not_found_error_when_repository_reports_unknown_plan(self, use_case, mock_user_repository, sample_user):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.return_value = PlanNotFoundError(id=9)

        # Act
        result = await use_case.execute(full_command(sample_user, plan_id=9))

        # Assert
        assert isinstance(result, PlanNotFoundError)
        assert result.id == 9

    @pytest.mark.asyncio
    async def test_should_return_organization_not_found_error_when_repository_reports_unknown_organization(
        self, use_case, mock_user_repository, sample_user
    ):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.return_value = OrganizationNotFoundError(id=8)

        # Act
        result = await use_case.execute(full_command(sample_user, organization_id=8))

        # Assert
        assert isinstance(result, OrganizationNotFoundError)
        assert result.id == 8

    @pytest.mark.asyncio
    async def test_should_return_user_already_exists_error_when_email_is_taken(self, use_case, mock_user_repository, sample_user):
        # Arrange
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.return_value = UserAlreadyExistsError(email="taken@example.com")

        # Act
        result = await use_case.execute(full_command(sample_user, email="taken@example.com"))

        # Assert
        assert isinstance(result, UserAlreadyExistsError)
        assert result.email == "taken@example.com"

    @pytest.mark.asyncio
    async def test_should_grant_the_platform_admin_to_the_user_when_the_new_role_is_admin(
        self, use_case, mock_user_repository, mock_role_repository, mock_user_authorization, sample_user
    ):
        # Arrange
        roles = {2: RoleFactory(id=2, permissions=[]), 3: RoleFactory(id=3, permissions=[PermissionType.ADMIN])}
        mock_role_repository.get_role_with_permissions_by_id.side_effect = lambda role_id: roles[role_id]
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.side_effect = lambda user: user

        # Act
        result = await use_case.execute(full_command(sample_user, role_id=3))

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        mock_user_authorization.grant_platform_admin.assert_awaited_once_with(user_id=sample_user.id)
        mock_user_authorization.revoke_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_revoke_the_platform_admin_of_the_user_when_the_new_role_is_not_admin(
        self, use_case, mock_user_repository, mock_role_repository, mock_user_authorization, sample_user
    ):
        # Arrange
        roles = {2: RoleFactory(id=2, permissions=[PermissionType.ADMIN]), 3: RoleFactory(id=3, permissions=[])}
        mock_role_repository.get_role_with_permissions_by_id.side_effect = lambda role_id: roles[role_id]
        mock_user_repository.get_user_by_id.return_value = sample_user
        mock_user_repository.update_user.side_effect = lambda user: user

        # Act
        result = await use_case.execute(full_command(sample_user, role_id=3))

        # Assert
        assert isinstance(result, UpdateUserUseCaseSuccess)
        mock_user_authorization.revoke_platform_admin.assert_awaited_once_with(user_id=sample_user.id)
        mock_user_authorization.grant_platform_admin.assert_not_awaited()
