from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.organization import OrganizationAuthorization, OrganizationRepository
from api.domain.organization.entities import DEFAULT_ORGANIZATION_NAME
from api.domain.organization.errors import OrganizationAlreadyExistsError, OrganizationNotFoundError
from api.domain.plan import PlanRepository
from api.domain.plan.entities import Plan
from api.domain.plan.errors import PlanAlreadyExistsError, PlanNotFoundError
from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import DEFAULT_PROJECT_NAME, Project, ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectUserAlreadyExistsError
from api.domain.user import BootstrapAuthorization, UserPasswordEncoder, UserRepository
from api.domain.user.errors import UserAlreadyExistsError, UserNotFoundError
from api.tests.unit.use_case.factories import OrganizationFactory, UserFactory
from api.use_cases.admin import BootstrapAdminCommand, BootstrapAdminUseCase, BootstrapAdminUseCaseSkipped, BootstrapAdminUseCaseSuccess


@pytest.fixture
def mock_user_repository(command):
    repository = create_autospec(UserRepository, instance=True, spec_set=True)
    repository.get_user_by_email.return_value = UserNotFoundError(email=command.email)
    return repository


@pytest.fixture
def mock_organization_repository():
    repository = create_autospec(OrganizationRepository, instance=True, spec_set=True)
    repository.get_organization_by_name.return_value = OrganizationFactory(id=1, name=DEFAULT_ORGANIZATION_NAME)
    return repository


@pytest.fixture
def mock_plan_repository():
    repository = create_autospec(PlanRepository, instance=True, spec_set=True)
    repository.get_plan_by_name.return_value = Plan(id=30, name=BootstrapAdminUseCase.BOOTSTRAP_ADMIN_PLAN_NAME, policies=[])
    return repository


@pytest.fixture
def mock_user_password_encoder():
    encoder = create_autospec(UserPasswordEncoder, instance=True, spec_set=True)
    encoder.encode_password.return_value = "$2b$12$encodedpasswordhash"
    return encoder


@pytest.fixture
def mock_bootstrap_authorization():
    authorization = create_autospec(BootstrapAuthorization, instance=True, spec_set=True)
    authorization.get_platform_admin_ids.return_value = []
    return authorization


@pytest.fixture
def mock_project_repository():
    repository = create_autospec(ProjectRepository, instance=True, spec_set=True)
    repository.create_project.return_value = Project(
        id=4,
        name=DEFAULT_PROJECT_NAME,
        organization_id=3,
        default=True,
        created=datetime(2030, 1, 1, tzinfo=UTC),
        updated=datetime(2030, 1, 1, tzinfo=UTC),
    )
    return repository


@pytest.fixture
def mock_project_user_repository():
    repository = create_autospec(ProjectUserRepository, instance=True, spec_set=True)
    repository.add_project_user.return_value = ProjectUser(
        project_id=4, user_id=11, role=ProjectUserRole.USER, created=datetime(2030, 1, 1, tzinfo=UTC)
    )
    return repository


@pytest.fixture
def mock_organization_authorization():
    return create_autospec(OrganizationAuthorization, instance=True, spec_set=True)


@pytest.fixture
def mock_project_authorization():
    return create_autospec(ProjectAuthorization, instance=True, spec_set=True)


@pytest.fixture
def use_case(
    mock_user_repository,
    mock_organization_repository,
    mock_project_repository,
    mock_project_user_repository,
    mock_plan_repository,
    mock_user_password_encoder,
    mock_bootstrap_authorization,
    mock_organization_authorization,
    mock_project_authorization,
):
    return BootstrapAdminUseCase(
        user_repository=mock_user_repository,
        organization_repository=mock_organization_repository,
        project_repository=mock_project_repository,
        project_user_repository=mock_project_user_repository,
        plan_repository=mock_plan_repository,
        user_password_encoder=mock_user_password_encoder,
        bootstrap_authorization=mock_bootstrap_authorization,
        organization_authorization=mock_organization_authorization,
        project_authorization=mock_project_authorization,
    )


@pytest.fixture
def command():
    return BootstrapAdminCommand(email="admin@opengatellm.org", password="s3cr3t")


class TestBootstrapAdminUserUseCase:
    @pytest.mark.asyncio
    async def test_should_create_the_user_without_role_and_grant_admin_when_there_is_no_admin(
        self, use_case, mock_user_repository, mock_user_password_encoder, mock_bootstrap_authorization, command
    ):
        # Arrange
        mock_user_repository.create_user.return_value = UserFactory(id=10, email=command.email, role_id=None)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSuccess(user_id=10, email=command.email)
        mock_user_password_encoder.encode_password.assert_called_once_with(password=command.password)
        mock_user_repository.create_user.assert_awaited_once_with(
            email=command.email,
            password="$2b$12$encodedpasswordhash",
            plan_id=30,
            organization_id=1,
            name=BootstrapAdminUseCase.BOOTSTRAP_ADMIN_USER_NAME,
        )
        mock_bootstrap_authorization.grant_platform_admin.assert_awaited_once_with(user_id=10)

    @pytest.mark.asyncio
    async def test_should_add_the_created_admin_to_its_organization_when_creating_it(
        self, use_case, mock_user_repository, mock_organization_authorization, command
    ):
        # Arrange
        mock_user_repository.create_user.return_value = UserFactory(id=11, email=command.email, organization_id=1)

        # Act
        await use_case.execute(command)

        # Assert
        mock_organization_authorization.add_organization_user.assert_awaited_once_with(organization_id=1, user_id=11)

    @pytest.mark.asyncio
    async def test_should_add_the_created_admin_to_the_default_project_of_its_organization_when_creating_it(
        self, use_case, mock_user_repository, mock_project_repository, mock_project_user_repository, mock_project_authorization, command
    ):
        # Arrange
        mock_user_repository.create_user.return_value = UserFactory(id=11, email=command.email, organization_id=1)
        mock_project_repository.get_default_project.return_value = Project(
            id=4,
            name=DEFAULT_PROJECT_NAME,
            organization_id=1,
            default=True,
            created=datetime(2030, 1, 1, tzinfo=UTC),
            updated=datetime(2030, 1, 1, tzinfo=UTC),
        )

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSuccess(user_id=11, email=command.email)
        mock_project_repository.get_default_project.assert_awaited_once_with(organization_id=1)
        mock_project_user_repository.add_project_user.assert_awaited_once_with(project_id=4, user_id=11, role=ProjectUserRole.USER)
        mock_project_authorization.add_project_user.assert_awaited_once_with(project_id=4, user_id=11)

    @pytest.mark.asyncio
    async def test_should_skip_without_writing_authorizations_when_the_admin_cannot_join_the_default_project(
        self,
        use_case,
        mock_user_repository,
        mock_project_user_repository,
        mock_organization_authorization,
        mock_project_authorization,
        mock_bootstrap_authorization,
        command,
    ):
        # Arrange
        mock_user_repository.create_user.return_value = UserFactory(id=11, email=command.email, organization_id=1)
        mock_project_user_repository.add_project_user.return_value = ProjectUserAlreadyExistsError(project_id=4, user_id=11)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSkipped()
        mock_organization_authorization.add_organization_user.assert_not_awaited()
        mock_project_authorization.add_project_user.assert_not_awaited()
        mock_bootstrap_authorization.grant_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_skip_with_the_first_admin_when_there_are_admins(
        self, use_case, mock_user_repository, mock_bootstrap_authorization, command
    ):
        # Arrange
        mock_bootstrap_authorization.get_platform_admin_ids.return_value = [7, 8]
        mock_user_repository.get_user_by_id.return_value = UserFactory(id=7, email="first@opengatellm.org")

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSkipped(user_id=7, email="first@opengatellm.org")
        mock_user_repository.get_user_by_id.assert_awaited_once_with(user_id=7)
        mock_user_repository.create_user.assert_not_awaited()
        mock_bootstrap_authorization.grant_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_skip_with_the_next_admin_when_the_first_one_no_longer_exists(
        self, use_case, mock_user_repository, mock_bootstrap_authorization, command
    ):
        # Arrange
        mock_bootstrap_authorization.get_platform_admin_ids.return_value = [7, 8]
        mock_user_repository.get_user_by_id.side_effect = [UserNotFoundError(id=7), UserFactory(id=8, email="second@opengatellm.org")]

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSkipped(user_id=8, email="second@opengatellm.org")
        mock_bootstrap_authorization.grant_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_grant_admin_when_no_admin_exists_anymore(self, use_case, mock_user_repository, mock_bootstrap_authorization, command):
        # Arrange
        mock_bootstrap_authorization.get_platform_admin_ids.return_value = [7]
        mock_user_repository.get_user_by_id.return_value = UserNotFoundError(id=7)
        mock_user_repository.create_user.return_value = UserFactory(id=10, email=command.email)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSuccess(user_id=10, email=command.email)
        mock_bootstrap_authorization.grant_platform_admin.assert_awaited_once_with(user_id=10)

    @pytest.mark.asyncio
    async def test_should_grant_admin_to_the_existing_user_when_the_email_exists(
        self, use_case, mock_user_repository, mock_bootstrap_authorization, command
    ):
        # Arrange
        mock_user_repository.get_user_by_email.return_value = UserFactory(id=20, email=command.email)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSuccess(user_id=20, email=command.email)
        mock_user_repository.get_user_by_email.assert_awaited_once_with(email=command.email)
        mock_user_repository.create_user.assert_not_awaited()
        mock_user_repository.update_user.assert_not_awaited()
        mock_bootstrap_authorization.grant_platform_admin.assert_awaited_once_with(user_id=20)

    @pytest.mark.asyncio
    async def test_should_skip_when_create_user_conflicts_because_another_worker_took_over(
        self, use_case, mock_user_repository, mock_bootstrap_authorization, command
    ):
        # Arrange
        mock_user_repository.create_user.return_value = UserAlreadyExistsError(email=command.email)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSkipped()
        mock_user_repository.update_user.assert_not_awaited()
        mock_bootstrap_authorization.grant_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_create_bootstrap_admin_plan_without_policies_when_it_does_not_exist(
        self, use_case, mock_user_repository, mock_plan_repository, command
    ):
        # Arrange
        mock_plan_repository.get_plan_by_name.return_value = PlanNotFoundError(name=BootstrapAdminUseCase.BOOTSTRAP_ADMIN_PLAN_NAME)
        mock_plan_repository.create_plan.return_value = Plan(id=31, name=BootstrapAdminUseCase.BOOTSTRAP_ADMIN_PLAN_NAME, policies=[])
        mock_user_repository.create_user.return_value = UserFactory(id=12, email=command.email, plan_id=31)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, BootstrapAdminUseCaseSuccess)
        mock_plan_repository.create_plan.assert_awaited_once_with(name=BootstrapAdminUseCase.BOOTSTRAP_ADMIN_PLAN_NAME, policies=[])
        assert mock_user_repository.create_user.await_args.kwargs["plan_id"] == 31

    @pytest.mark.asyncio
    async def test_should_skip_when_create_plan_conflicts_because_another_worker_took_over(
        self, use_case, mock_user_repository, mock_plan_repository, command
    ):
        # Arrange
        mock_plan_repository.get_plan_by_name.return_value = PlanNotFoundError(name=BootstrapAdminUseCase.BOOTSTRAP_ADMIN_PLAN_NAME)
        mock_plan_repository.create_plan.return_value = PlanAlreadyExistsError(name=BootstrapAdminUseCase.BOOTSTRAP_ADMIN_PLAN_NAME)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSkipped()
        mock_user_repository.create_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_create_and_register_the_default_organization_and_its_project_when_it_does_not_exist(
        self,
        use_case,
        mock_user_repository,
        mock_organization_repository,
        mock_organization_authorization,
        mock_project_repository,
        mock_project_authorization,
        command,
    ):
        # Arrange
        mock_organization_repository.get_organization_by_name.return_value = OrganizationNotFoundError(name=DEFAULT_ORGANIZATION_NAME)
        mock_organization_repository.create_organization.return_value = OrganizationFactory(id=3, name=DEFAULT_ORGANIZATION_NAME)
        mock_user_repository.create_user.return_value = UserFactory(id=11, email=command.email, organization_id=3)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSuccess(user_id=11, email=command.email)
        mock_organization_repository.create_organization.assert_awaited_once_with(name=DEFAULT_ORGANIZATION_NAME)
        mock_organization_authorization.register_organization.assert_awaited_once_with(organization_id=3)
        mock_project_repository.create_project.assert_awaited_once_with(organization_id=3, name=DEFAULT_PROJECT_NAME, default=True)
        mock_project_authorization.register_project.assert_awaited_once_with(project_id=4, organization_id=3)
        assert mock_user_repository.create_user.await_args.kwargs["organization_id"] == 3

    @pytest.mark.asyncio
    async def test_should_skip_without_registering_a_project_when_the_project_cannot_be_created(
        self, use_case, mock_user_repository, mock_organization_repository, mock_project_repository, mock_project_authorization, command
    ):
        # Arrange
        mock_organization_repository.get_organization_by_name.return_value = OrganizationNotFoundError(name=DEFAULT_ORGANIZATION_NAME)
        mock_organization_repository.create_organization.return_value = OrganizationFactory(id=3, name=DEFAULT_ORGANIZATION_NAME)
        mock_project_repository.create_project.return_value = OrganizationNotFoundError(id=3)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSkipped()
        mock_project_authorization.register_project.assert_not_awaited()
        mock_user_repository.create_user.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_reuse_the_default_organization_without_registering_it_or_creating_a_project_when_it_already_exists(
        self, use_case, mock_user_repository, mock_organization_repository, mock_organization_authorization, mock_project_repository, command
    ):
        # Arrange
        mock_organization_repository.get_organization_by_name.return_value = OrganizationFactory(id=8, name=DEFAULT_ORGANIZATION_NAME)
        mock_user_repository.create_user.return_value = UserFactory(id=11, email=command.email, organization_id=8)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSuccess(user_id=11, email=command.email)
        mock_organization_repository.get_organization_by_name.assert_awaited_once_with(name=DEFAULT_ORGANIZATION_NAME)
        mock_organization_repository.create_organization.assert_not_awaited()
        mock_organization_authorization.register_organization.assert_not_awaited()
        mock_project_repository.create_project.assert_not_awaited()
        assert mock_user_repository.create_user.await_args.kwargs["organization_id"] == 8

    @pytest.mark.asyncio
    async def test_should_skip_when_create_organization_conflicts_because_another_worker_took_over(
        self, use_case, mock_user_repository, mock_organization_repository, mock_bootstrap_authorization, command
    ):
        # Arrange
        mock_organization_repository.get_organization_by_name.return_value = OrganizationNotFoundError(name=DEFAULT_ORGANIZATION_NAME)
        mock_organization_repository.create_organization.return_value = OrganizationAlreadyExistsError(name=DEFAULT_ORGANIZATION_NAME)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == BootstrapAdminUseCaseSkipped()
        mock_user_repository.create_user.assert_not_awaited()
        mock_bootstrap_authorization.grant_platform_admin.assert_not_awaited()
