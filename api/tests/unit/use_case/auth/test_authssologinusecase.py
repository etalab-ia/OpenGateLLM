from datetime import UTC, datetime
from unittest.mock import AsyncMock, create_autospec

import pytest

from api.domain.auth.errors import SSOAccessDeniedError, SsoInvalidSessionError, SsoProviderNotAvailableError
from api.domain.key.entities import Key
from api.domain.organization import OrganizationAuthorization
from api.domain.project import ProjectAuthorization, ProjectRepository
from api.domain.role import RoleRepository
from api.domain.role.errors import RoleNotFoundError
from api.domain.user import UserAuthorization
from api.domain.user.errors import UserAlreadyExistsError, UserNotFoundError
from api.tests.unit.use_case.factories import RoleFactory, UserFactory
from api.use_cases.auth import AuthSsoLoginCommand, AuthSsoLoginUseCase, AuthSsoLoginUseCaseSuccess

DEFAULT_ROLE_ID = 10
DEFAULT_ORGANIZATION_ID = 1
DEFAULT_PLAN_ID = 20
SESSION_COOKIE = "_oauth2_proxy_opengatellm=abc123"
ISSUER_URL = "https://issuer.example.com"
SUBJECT = "oidc-subject"
TOKEN_EXPIRES = 1893456000
EMAIL = "user@test.com"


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
def role_repository():
    mock_role_repository = create_autospec(RoleRepository, instance=True, spec_set=True)
    mock_role_repository.get_role_with_permissions_by_id.return_value = RoleFactory(user=True, permissions=[])
    return mock_role_repository


@pytest.fixture
def mock_user_authorization():
    mock = create_autospec(UserAuthorization, instance=True, spec_set=True)
    mock.is_platform_admin.return_value = False
    return mock


@pytest.fixture
def auth_sso_session_validator():
    return AsyncMock()


@pytest.fixture
def organization_authorization():
    return AsyncMock(spec=OrganizationAuthorization)


@pytest.fixture
def mock_project_repository():
    return create_autospec(ProjectRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_project_authorization():
    return create_autospec(ProjectAuthorization, instance=True, spec_set=True)


@pytest.fixture
def use_case(
    key_repository,
    organization_repository,
    user_repository,
    role_repository,
    auth_sso_session_validator,
    organization_authorization,
    mock_project_repository,
    mock_project_authorization,
    mock_user_authorization,
):
    return AuthSsoLoginUseCase(
        key_repository=key_repository,
        organization_repository=organization_repository,
        user_repository=user_repository,
        role_repository=role_repository,
        auth_sso_session_validator=auth_sso_session_validator,
        organization_authorization=organization_authorization,
        project_repository=mock_project_repository,
        project_authorization=mock_project_authorization,
        user_authorization=mock_user_authorization,
        auth_login_type="oidc",
        auth_sso_default_role_id=DEFAULT_ROLE_ID,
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
        "role_id": DEFAULT_ROLE_ID,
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
        role_repository,
        auth_sso_session_validator,
        organization_authorization,
        mock_project_repository,
        mock_project_authorization,
        mock_user_authorization,
        default_command,
    ):
        # Arrange
        use_case = AuthSsoLoginUseCase(
            key_repository=key_repository,
            organization_repository=organization_repository,
            user_repository=user_repository,
            role_repository=role_repository,
            auth_sso_session_validator=auth_sso_session_validator,
            organization_authorization=organization_authorization,
            project_repository=mock_project_repository,
            project_authorization=mock_project_authorization,
            user_authorization=mock_user_authorization,
            auth_login_type="password",
            auth_sso_default_role_id=DEFAULT_ROLE_ID,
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
        key_repository.upsert_key.assert_awaited_once()
        expire = key_repository.upsert_key.await_args.kwargs["expire"]
        assert expire == datetime.fromtimestamp(TOKEN_EXPIRES, tz=UTC)

    @pytest.mark.asyncio
    async def test_should_update_role_organization_and_claims_when_they_change(
        self,
        use_case,
        key_repository,
        user_repository,
        auth_sso_session_validator,
        organization_authorization,
        default_command,
    ):
        # Arrange
        user = _existing_user(claims={"old": True})
        updated_user = user.model_copy(update={"role_id": 20, "organization_id": 5, "claims": default_command.claims, "name": "Custom Name"})
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = user
        user_repository.update_user.return_value = updated_user
        key_repository.upsert_key.return_value = _playground_key()
        use_case.get_role_id = AsyncMock(return_value=20)
        use_case.get_organization_id = AsyncMock(return_value=5)
        use_case.get_user_name = AsyncMock(return_value="Custom Name")

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        user_repository.update_user.assert_awaited_once()
        updated = user_repository.update_user.await_args.kwargs["user"]
        assert updated.email == EMAIL
        assert updated.role_id == 20
        assert updated.organization_id == 5
        assert updated.name == "Custom Name"
        assert updated.claims == default_command.claims
        organization_authorization.remove_organization_user.assert_awaited_once_with(organization_id=DEFAULT_ORGANIZATION_ID, user_id=1)
        organization_authorization.add_organization_user.assert_awaited_once_with(organization_id=5, user_id=1)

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
    async def test_should_create_user_when_user_does_not_exist(
        self,
        use_case,
        key_repository,
        user_repository,
        auth_sso_session_validator,
        organization_authorization,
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
            role_id=DEFAULT_ROLE_ID,
            plan_id=DEFAULT_PLAN_ID,
            email=EMAIL,
            name=None,
            organization_id=DEFAULT_ORGANIZATION_ID,
            sub=SUBJECT,
            iss=ISSUER_URL,
            claims={"name": "Test User"},
        )
        organization_authorization.add_organization_user.assert_awaited_once_with(organization_id=DEFAULT_ORGANIZATION_ID, user_id=7)

    @pytest.mark.asyncio
    async def test_should_return_role_not_found_error_when_default_role_does_not_exist(
        self,
        use_case,
        user_repository,
        auth_sso_session_validator,
        default_command,
    ):
        # Arrange
        error = RoleNotFoundError(id=DEFAULT_ROLE_ID)
        auth_sso_session_validator.validate_session.return_value = EMAIL
        user_repository.get_user_by_iss_and_sub.return_value = UserNotFoundError()
        user_repository.get_user_by_email.return_value = UserNotFoundError(email=EMAIL)
        user_repository.create_user.return_value = error

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, RoleNotFoundError)
        assert result.id == DEFAULT_ROLE_ID

    @pytest.mark.asyncio
    async def test_should_return_user_already_exists_error_when_update_user_fails(
        self,
        use_case,
        key_repository,
        user_repository,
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


class TestAuthSsoLoginUseCasePlatformAdmin:
    @pytest.fixture(autouse=True)
    def setup(self, auth_sso_session_validator, user_repository, key_repository):
        auth_sso_session_validator.validate_session.return_value = EMAIL
        key_repository.upsert_key.return_value = _playground_key(user_id=1)
        user_repository.get_user_by_iss_and_sub.return_value = _existing_user()

    @pytest.mark.asyncio
    async def test_should_grant_platform_admin_when_the_role_is_admin_and_the_user_is_not(
        self, use_case, role_repository, mock_user_authorization, default_command
    ):
        # Arrange
        role_repository.get_role_with_permissions_by_id.return_value = RoleFactory(admin=True)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        role_repository.get_role_with_permissions_by_id.assert_awaited_once_with(role_id=DEFAULT_ROLE_ID)
        mock_user_authorization.grant_platform_admin.assert_awaited_once_with(user_id=1)
        mock_user_authorization.revoke_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_revoke_platform_admin_when_the_role_is_not_admin_and_the_user_is(self, use_case, mock_user_authorization, default_command):
        # Arrange
        mock_user_authorization.is_platform_admin.return_value = True

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        mock_user_authorization.revoke_platform_admin.assert_awaited_once_with(user_id=1)
        mock_user_authorization.grant_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("is_admin", [True, False])
    async def test_should_not_write_openfga_when_the_role_and_the_user_agree(
        self, use_case, role_repository, mock_user_authorization, default_command, is_admin
    ):
        # Arrange
        role_repository.get_role_with_permissions_by_id.return_value = RoleFactory(admin=True) if is_admin else RoleFactory(user=True, permissions=[])
        mock_user_authorization.is_platform_admin.return_value = is_admin

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        mock_user_authorization.grant_platform_admin.assert_not_awaited()
        mock_user_authorization.revoke_platform_admin.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_use_the_new_role_when_the_role_changes_at_login(
        self, use_case, user_repository, role_repository, mock_user_authorization, default_command
    ):
        # Arrange
        new_role_id = DEFAULT_ROLE_ID + 1
        user_repository.get_user_by_iss_and_sub.return_value = _existing_user(role_id=new_role_id)
        user_repository.update_user.side_effect = lambda user: user
        role_repository.get_role_with_permissions_by_id.return_value = RoleFactory(admin=True)

        # Act
        await use_case.execute(default_command)

        # Assert
        user_repository.update_user.assert_awaited_once()
        role_repository.get_role_with_permissions_by_id.assert_awaited_once_with(role_id=DEFAULT_ROLE_ID)
        mock_user_authorization.grant_platform_admin.assert_awaited_once_with(user_id=1)

    @pytest.mark.asyncio
    async def test_should_grant_platform_admin_when_the_user_is_created_with_an_admin_role(
        self, use_case, user_repository, role_repository, mock_user_authorization, default_command
    ):
        # Arrange
        user_repository.get_user_by_iss_and_sub.return_value = UserNotFoundError()
        user_repository.get_user_by_email.return_value = UserNotFoundError(email=EMAIL)
        user_repository.create_user.return_value = _existing_user(id=7)
        role_repository.get_role_with_permissions_by_id.return_value = RoleFactory(admin=True)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, AuthSsoLoginUseCaseSuccess)
        mock_user_authorization.grant_platform_admin.assert_awaited_once_with(user_id=7)

    @pytest.mark.asyncio
    async def test_should_return_role_not_found_error_when_the_role_of_the_user_does_not_exist(
        self, use_case, role_repository, mock_user_authorization, key_repository, default_command
    ):
        # Arrange
        role_repository.get_role_with_permissions_by_id.return_value = RoleNotFoundError(id=DEFAULT_ROLE_ID)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, RoleNotFoundError)
        mock_user_authorization.is_platform_admin.assert_not_awaited()
        key_repository.upsert_key.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_raise_and_issue_no_key_when_openfga_fails(
        self, use_case, role_repository, mock_user_authorization, key_repository, default_command
    ):
        # Arrange
        role_repository.get_role_with_permissions_by_id.return_value = RoleFactory(admin=True)
        mock_user_authorization.grant_platform_admin.side_effect = RuntimeError("OpenFGA unavailable")

        # Act / Assert
        with pytest.raises(RuntimeError):
            await use_case.execute(default_command)
        key_repository.upsert_key.assert_not_awaited()
