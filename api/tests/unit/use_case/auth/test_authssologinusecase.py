from datetime import UTC, datetime
from unittest.mock import AsyncMock, create_autospec

import pytest

from api.domain.auth.errors import SSOAccessDeniedError, SsoInvalidSessionError, SsoProviderNotAvailableError
from api.domain.key.entities import Key
from api.domain.organization import OrganizationAuthorization
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectUserAlreadyExistsError
from api.domain.user import UserAuthorization
from api.domain.user.entities import PlatformAccess, PlatformPermission
from api.domain.user.errors import UserAlreadyExistsError, UserNotFoundError
from api.tests.unit.use_case.factories import UserFactory
from api.use_cases.auth import AuthSsoLoginCommand, AuthSsoLoginUseCase, AuthSsoLoginUseCaseSuccess

DEFAULT_ORGANIZATION_ID = 1
DEFAULT_PLAN_ID = 20
SESSION_COOKIE = "_oauth2_proxy_opengatellm=abc123"
ISSUER_URL = "https://issuer.example.com"
SUBJECT = "oidc-subject"
TOKEN_EXPIRES = 1893456000
EMAIL = "user@test.com"
DEFAULT_PROJECT_ID = 3


@pytest.fixture
def key_repository():
    return AsyncMock()


@pytest.fixture
def organization_repository():
    return AsyncMock()


@pytest.fixture
def user_repository():
    return AsyncMock()


@pytest.fixture
def mock_user_authorization():
    authorization = create_autospec(UserAuthorization, instance=True, spec_set=True)
    authorization.get_platform_access.return_value = PlatformAccess()
    return authorization


@pytest.fixture
def auth_sso_session_validator():
    return AsyncMock()


@pytest.fixture
def organization_authorization():
    return AsyncMock(spec=OrganizationAuthorization)


@pytest.fixture
def mock_project_repository():
    repository = create_autospec(ProjectRepository, instance=True, spec_set=True)
    repository.get_default_project.side_effect = lambda organization_id: Project(
        id=DEFAULT_PROJECT_ID,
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
    key_repository,
    organization_repository,
    user_repository,
    mock_user_authorization,
    auth_sso_session_validator,
    organization_authorization,
    mock_project_repository,
    mock_project_authorization,
    mock_project_user_repository,
):
    return AuthSsoLoginUseCase(
        key_repository=key_repository,
        organization_repository=organization_repository,
        user_repository=user_repository,
        user_authorization=mock_user_authorization,
        auth_sso_session_validator=auth_sso_session_validator,
        organization_authorization=organization_authorization,
        project_repository=mock_project_repository,
        project_authorization=mock_project_authorization,
        project_user_repository=mock_project_user_repository,
        auth_login_type="oidc",
        auth_sso_default_organization_id=DEFAULT_ORGANIZATION_ID,
        auth_sso_default_plan_id=DEFAULT_PLAN_ID,
    )


@pytest.fixture
def default_command():
    return AuthSsoLoginCommand(
        session_cookie=SESSION_COOKIE,
        sub=SUBJECT,
        iss=ISSUER_URL,
        exp=TOKEN_EXPIRES,
        claims={"name": "Test User"},
    )


def _playground_key(user_id: int = 1) -> Key:
    return Key(
        id=42,
        name="playground",
        user_id=user_id,
        value="sk-test-token",
        expires=datetime(2030, 1, 1, tzinfo=UTC),
        created=datetime(2030, 1, 1, tzinfo=UTC),
    )


def _existing_user(**overrides):
    values = {
        "id": 1,
        "email": EMAIL,
        "name": None,
        "sub": SUBJECT,
        "iss": ISSUER_URL,
        "plan_id": DEFAULT_PLAN_ID,
        "organization_id": DEFAULT_ORGANIZATION_ID,
        "claims": {"name": "Test User"},
    }
    values.update(overrides)
    return UserFactory(**values)


class TestAuthSsoLoginUseCase:
    @pytest.mark.asyncio
    async def test_should_return_invalid_session_error_when_login_type_is_password(
        self,
        key_repository,
        organization_repository,
        user_repository,
        mock_user_authorization,
        auth_sso_session_validator,
        organization_authorization,
        mock_project_repository,
        mock_project_authorization,
        mock_project_user_repository,
        default_command,
    ):
        # Arrange
        use_case = AuthSsoLoginUseCase(
            key_repository=key_repository,
            organization_repository=organization_repository,
            user_repository=user_repository,
            user_authorization=mock_user_authorization,
            auth_sso_session_validator=auth_sso_session_validator,
            organization_authorization=organization_authorization,
            project_repository=mock_project_repository,
            project_authorization=mock_project_authorization,
            project_user_repository=mock_project_user_repository,
            auth_login_type="password",
            auth_sso_default_organization_id=DEFAULT_ORGANIZATION_ID,
            auth_sso_default_plan_id=DEFAULT_PLAN_ID,
        )

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, SsoInvalidSessionError)
        auth_sso_session_validator.validate_session.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_refresh_playground_key_when_user_exists_and_session_is_valid(
        self,
        use_case,
        key_repository,
        user_repository,
        auth_sso_session_validator,
        organization_authorization,
        mock_project_user_repository,
        default_command,
    ):
        # Arrange
        user = _existing_user()
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = user
        key_repository.upsert_key.return_value = _playground_key(user_id=1)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        assert result.key.id == 42
        auth_sso_session_validator.validate_session.assert_awaited_once_with(session_cookie=SESSION_COOKIE)
        user_repository.get_user_by_iss_and_sub.assert_awaited_once_with(iss=ISSUER_URL, sub=SUBJECT)
        user_repository.update_user.assert_not_awaited()
        organization_authorization.add_organization_user.assert_not_awaited()
        organization_authorization.remove_organization_user.assert_not_awaited()
        mock_project_user_repository.add_project_user.assert_not_awaited()
        mock_project_user_repository.remove_user_from_organization_projects.assert_not_awaited()
        key_repository.upsert_key.assert_awaited_once()
        expire = key_repository.upsert_key.await_args.kwargs["expire"]
        assert expire == datetime.fromtimestamp(TOKEN_EXPIRES, tz=UTC)

    @pytest.mark.asyncio
    async def test_should_move_the_user_from_the_projects_of_their_previous_organization_to_the_new_default_project_when_the_organization_changes(
        self,
        use_case,
        key_repository,
        user_repository,
        auth_sso_session_validator,
        organization_authorization,
        mock_project_repository,
        mock_project_user_repository,
        mock_project_authorization,
        default_command,
    ):
        # Arrange
        user = _existing_user(claims={"old": True})
        updated_user = user.model_copy(update={"organization_id": 5, "claims": default_command.claims, "name": "Custom Name"})
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = user
        user_repository.update_user.return_value = updated_user
        key_repository.upsert_key.return_value = _playground_key()
        use_case.get_organization_id = AsyncMock(return_value=5)
        use_case.get_user_name = AsyncMock(return_value="Custom Name")
        mock_project_user_repository.remove_user_from_organization_projects.return_value = [
            ProjectUser(project_id=10, user_id=1, role=ProjectUserRole.ADMIN, created=datetime(2030, 1, 1, tzinfo=UTC)),
            ProjectUser(project_id=11, user_id=1, role=ProjectUserRole.USER, created=datetime(2030, 1, 1, tzinfo=UTC)),
        ]

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        user_repository.update_user.assert_awaited_once()
        updated = user_repository.update_user.await_args.kwargs["user"]
        assert updated.email == EMAIL
        assert updated.organization_id == 5
        assert updated.name == "Custom Name"
        assert updated.claims == default_command.claims
        organization_authorization.remove_organization_user.assert_awaited_once_with(organization_id=DEFAULT_ORGANIZATION_ID, user_id=1)
        organization_authorization.add_organization_user.assert_awaited_once_with(organization_id=5, user_id=1)
        mock_project_repository.get_default_project.assert_awaited_once_with(organization_id=5)
        mock_project_user_repository.add_project_user.assert_awaited_once_with(project_id=DEFAULT_PROJECT_ID, user_id=1, role=ProjectUserRole.USER)
        mock_project_authorization.add_project_user.assert_awaited_once_with(project_id=DEFAULT_PROJECT_ID, user_id=1)
        mock_project_user_repository.remove_user_from_organization_projects.assert_awaited_once_with(
            user_id=1, organization_id=DEFAULT_ORGANIZATION_ID
        )
        mock_project_authorization.remove_project_admin.assert_awaited_once_with(project_id=10, user_id=1)
        mock_project_authorization.remove_project_user.assert_awaited_once_with(project_id=11, user_id=1)

    @pytest.mark.asyncio
    async def test_should_update_plan_when_get_plan_id_returns_another_plan(
        self,
        use_case,
        key_repository,
        user_repository,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        user = _existing_user(plan_id=7)
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = user
        user_repository.update_user.side_effect = lambda user: user
        key_repository.upsert_key.return_value = _playground_key()
        use_case.get_plan_id = AsyncMock(return_value=30)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        updated = user_repository.update_user.await_args.kwargs["user"]
        assert updated.plan_id == 30

    @pytest.mark.asyncio
    async def test_should_update_email_when_session_email_changed_for_existing_user(
        self,
        use_case,
        user_repository,
        key_repository,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        new_email = "new@test.com"
        user = _existing_user()
        updated_user = user.model_copy(update={"email": new_email})
        auth_sso_session_validator.validate_session.return_value = new_email
        user_repository.get_user_by_iss_and_sub.return_value = user
        user_repository.update_user.return_value = updated_user
        key_repository.upsert_key.return_value = _playground_key()

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        user_repository.update_user.assert_awaited_once()
        assert user_repository.update_user.await_args.kwargs["user"].email == new_email

    @pytest.mark.asyncio
    async def test_should_link_existing_user_found_by_email_and_override_iss_sub(
        self,
        use_case,
        user_repository,
        key_repository,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        existing_user = _existing_user(
            id=2,
            sub="other-sub",
            iss="https://other-issuer.example.com",
            claims=None,
        )
        updated_user = existing_user.model_copy(
            update={
                "sub": SUBJECT,
                "iss": ISSUER_URL,
                "claims": default_command.claims,
            }
        )
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = UserNotFoundError()
        user_repository.get_user_by_email.return_value = existing_user
        user_repository.update_user.return_value = updated_user
        key_repository.upsert_key.return_value = _playground_key(user_id=2)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        user_repository.create_user.assert_not_awaited()
        user_repository.update_user.assert_awaited_once()
        updated = user_repository.update_user.await_args.kwargs["user"]
        assert updated.id == 2
        assert updated.sub == SUBJECT
        assert updated.iss == ISSUER_URL
        assert updated.claims == default_command.claims
        key_repository.upsert_key.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_should_return_sso_provider_not_available_error_when_session_validation_fails(
        self,
        use_case,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        error = SsoProviderNotAvailableError(message="Playground unavailable")
        auth_sso_session_validator.validate_session.return_value = error

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, SsoProviderNotAvailableError)
        assert result.message == "Playground unavailable"

    @pytest.mark.asyncio
    async def test_should_return_invalid_session_error_when_session_is_invalid(
        self,
        use_case,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        error = SsoInvalidSessionError(message="Invalid or expired oauth2-proxy session")
        auth_sso_session_validator.validate_session.return_value = error

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, SsoInvalidSessionError)
        assert result.message == "Invalid or expired oauth2-proxy session"

    @pytest.mark.asyncio
    async def test_should_return_sso_provider_not_available_error_when_access_policy_raises(
        self,
        use_case,
        user_repository,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        auth_sso_session_validator.validate_session.return_value = EMAIL
        use_case.has_access = AsyncMock(side_effect=RuntimeError("policy failed"))

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, SsoProviderNotAvailableError)
        user_repository.get_user_by_iss_and_sub.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_create_user_and_add_them_to_the_default_project_when_user_does_not_exist(
        self,
        use_case,
        key_repository,
        user_repository,
        auth_sso_session_validator,
        organization_authorization,
        mock_project_repository,
        mock_project_user_repository,
        mock_project_authorization,
        default_command,
    ):
        # Arrange
        created_user = _existing_user(id=7)
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = UserNotFoundError()
        user_repository.get_user_by_email.return_value = UserNotFoundError(email=EMAIL)
        user_repository.create_user.return_value = created_user
        key_repository.upsert_key.return_value = _playground_key(user_id=7)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        user_repository.create_user.assert_awaited_once_with(
            plan_id=DEFAULT_PLAN_ID,
            email=EMAIL,
            name=None,
            organization_id=DEFAULT_ORGANIZATION_ID,
            sub=SUBJECT,
            iss=ISSUER_URL,
            claims={"name": "Test User"},
        )
        organization_authorization.add_organization_user.assert_awaited_once_with(organization_id=DEFAULT_ORGANIZATION_ID, user_id=7)
        mock_project_repository.get_default_project.assert_awaited_once_with(organization_id=DEFAULT_ORGANIZATION_ID)
        mock_project_user_repository.add_project_user.assert_awaited_once_with(project_id=DEFAULT_PROJECT_ID, user_id=7, role=ProjectUserRole.USER)
        mock_project_authorization.add_project_user.assert_awaited_once_with(project_id=DEFAULT_PROJECT_ID, user_id=7)

    @pytest.mark.asyncio
    async def test_should_return_project_user_already_exists_error_without_writing_any_relation_when_the_created_user_is_already_in_the_default_project(
        self,
        use_case,
        key_repository,
        user_repository,
        auth_sso_session_validator,
        organization_authorization,
        mock_project_user_repository,
        mock_project_authorization,
        default_command,
    ):
        # Arrange
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = UserNotFoundError()
        user_repository.get_user_by_email.return_value = UserNotFoundError(email=EMAIL)
        user_repository.create_user.return_value = _existing_user(id=7)
        mock_project_user_repository.add_project_user.side_effect = None
        mock_project_user_repository.add_project_user.return_value = ProjectUserAlreadyExistsError(project_id=DEFAULT_PROJECT_ID, user_id=7)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert result == ProjectUserAlreadyExistsError(project_id=DEFAULT_PROJECT_ID, user_id=7)
        organization_authorization.add_organization_user.assert_not_awaited()
        mock_project_authorization.add_project_user.assert_not_awaited()
        key_repository.upsert_key.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_organization_not_found_error_when_default_organization_does_not_exist(
        self,
        use_case,
        user_repository,
        mock_user_authorization,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        error = OrganizationNotFoundError(id=DEFAULT_ORGANIZATION_ID)
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = UserNotFoundError()
        user_repository.get_user_by_email.return_value = UserNotFoundError(email=EMAIL)
        user_repository.create_user.return_value = error

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, OrganizationNotFoundError)
        assert result.id == DEFAULT_ORGANIZATION_ID
        mock_user_authorization.change_platform_access.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_user_already_exists_error_when_update_user_fails(
        self,
        use_case,
        key_repository,
        user_repository,
        mock_user_authorization,
        auth_sso_session_validator,
        organization_authorization,
        default_command,
    ):
        # Arrange
        user = _existing_user(claims={"old": True})
        error = UserAlreadyExistsError(email=EMAIL)
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = user
        user_repository.update_user.return_value = error

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, UserAlreadyExistsError)
        assert result.email == EMAIL
        key_repository.upsert_key.assert_not_awaited()
        mock_user_authorization.change_platform_access.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_deny_access_when_has_access_returns_false(
        self,
        use_case,
        user_repository,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        auth_sso_session_validator.validate_session.return_value = EMAIL
        use_case.has_access = AsyncMock(return_value=False)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, SSOAccessDeniedError)
        user_repository.get_user_by_iss_and_sub.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize(
        "is_admin,permissions,expected_access",
        [
            (True, [], PlatformAccess(is_admin=True)),
            (False, [PlatformPermission.CAN_READ_USER], PlatformAccess(permissions=frozenset({PlatformPermission.CAN_READ_USER}))),
        ],
    )
    async def test_should_give_the_access_returned_by_the_hooks_when_the_user_is_created(
        self,
        use_case,
        user_repository,
        mock_user_authorization,
        auth_sso_session_validator,
        default_command,
        is_admin,
        permissions,
        expected_access,
    ):
        # Arrange
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = UserNotFoundError()
        user_repository.get_user_by_email.return_value = UserNotFoundError(email=EMAIL)
        user_repository.create_user.return_value = _existing_user(id=7)
        use_case.get_is_admin = AsyncMock(return_value=is_admin)
        use_case.get_permissions = AsyncMock(return_value=permissions)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        use_case.get_is_admin.assert_awaited_once_with(claims=default_command.claims)
        use_case.get_permissions.assert_awaited_once_with(claims=default_command.claims)
        mock_user_authorization.change_platform_access.assert_awaited_once_with(user_id=7, access=expected_access)

    @pytest.mark.asyncio
    async def test_should_remove_the_access_of_an_existing_user_when_the_default_hooks_apply(
        self,
        use_case,
        user_repository,
        mock_user_authorization,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = _existing_user()
        mock_user_authorization.get_platform_access.return_value = PlatformAccess(is_admin=True)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        mock_user_authorization.get_platform_access.assert_awaited_once_with(user_id=1)
        mock_user_authorization.change_platform_access.assert_awaited_once_with(user_id=1, access=PlatformAccess())

    @pytest.mark.asyncio
    async def test_should_not_write_the_access_when_the_hooks_return_the_current_one(
        self,
        use_case,
        user_repository,
        mock_user_authorization,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = _existing_user()
        mock_user_authorization.get_platform_access.return_value = PlatformAccess(permissions=frozenset({PlatformPermission.CAN_READ_USER}))
        use_case.get_permissions = AsyncMock(return_value=[PlatformPermission.CAN_READ_USER])

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        mock_user_authorization.change_platform_access.assert_not_awaited()
