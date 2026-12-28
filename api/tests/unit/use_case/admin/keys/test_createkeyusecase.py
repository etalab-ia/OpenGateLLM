from datetime import UTC, datetime, timedelta
from unittest.mock import create_autospec, patch

import pytest

from api.domain.key import KeyAuthorization, KeyRepository
from api.domain.key.entities import SYSTEM_PLAYGROUND_KEY_NAME, Key
from api.domain.key.errors import KeyExpirationInvalidError, KeyNameReservedError, UserCannotCreateKeyError
from api.domain.user.errors import UserNotFoundError
from api.use_cases.admin.keys import CreateKeyCommand, CreateKeyUseCase, CreateKeyUseCaseSuccess


@pytest.fixture
def mock_key_repository():
    return create_autospec(KeyRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_key_authorization():
    authorization = create_autospec(KeyAuthorization, instance=True, spec_set=True)
    authorization.can_create_key.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_key_repository, mock_key_authorization):
    return CreateKeyUseCase(key_repository=mock_key_repository, key_authorization=mock_key_authorization)


@pytest.fixture
def use_case_with_max_expiration(mock_key_repository, mock_key_authorization):
    return CreateKeyUseCase(key_repository=mock_key_repository, key_authorization=mock_key_authorization, key_max_expiration_days=10)


@pytest.fixture
def default_command():
    return CreateKeyCommand(authenticated_user_id=1, user_id=1, name="my-key", expire=None)


@pytest.fixture
def created_key():
    return Key(
        id=42,
        name="my-key",
        user_id=1,
        value="sk-test-token",
        expires=None,
        created=datetime(2030, 1, 1, tzinfo=UTC),
    )


class TestCreateKeyUseCase:
    @pytest.mark.asyncio
    async def test_should_create_key_without_any_permission_when_the_user_creates_their_own_key(
        self, use_case, mock_key_repository, mock_key_authorization, created_key
    ):
        # Arrange
        command = CreateKeyCommand(authenticated_user_id=1, user_id=1, name="my-key", expire=None)
        mock_key_authorization.can_create_key.return_value = False
        mock_key_repository.create_key.return_value = created_key

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, CreateKeyUseCaseSuccess)
        assert result.key.id == 42
        assert result.key.name == "my-key"
        mock_key_repository.create_key.assert_awaited_once_with(user_id=1, name="my-key", expire=None)
        mock_key_authorization.can_create_key.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_create_key_when_the_user_is_allowed_to_create_the_key_of_another_user(
        self, use_case, mock_key_repository, mock_key_authorization, created_key
    ):
        # Arrange
        command = CreateKeyCommand(authenticated_user_id=7, user_id=1, name="my-key", expire=None)
        mock_key_repository.create_key.return_value = created_key

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == CreateKeyUseCaseSuccess(key=created_key)
        mock_key_authorization.can_create_key.assert_awaited_once_with(user_id=7)
        mock_key_repository.create_key.assert_awaited_once_with(user_id=1, name="my-key", expire=None)

    @pytest.mark.asyncio
    async def test_should_return_error_without_creating_when_the_user_is_not_allowed(self, use_case, mock_key_repository, mock_key_authorization):
        # Arrange
        mock_key_authorization.can_create_key.return_value = False
        command = CreateKeyCommand(authenticated_user_id=7, user_id=1, name="my-key", expire=None)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UserCannotCreateKeyError(user_id=7)
        mock_key_repository.create_key.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_user_not_found_error(self, use_case, mock_key_repository, default_command):
        # Arrange
        mock_key_repository.create_key.return_value = UserNotFoundError(id=1)

        # Act
        result = await use_case.execute(default_command)

        # Assert
        assert isinstance(result, UserNotFoundError)
        assert result.id == 1

    @pytest.mark.asyncio
    async def test_should_default_expiration_when_max_days_configured(
        self, use_case_with_max_expiration, mock_key_repository, default_command, created_key
    ):
        # Arrange
        mock_key_repository.create_key.return_value = created_key
        fixed_now = datetime(2030, 1, 1, 12, 0, 0, tzinfo=UTC)

        # Act
        with patch("api.use_cases.admin.keys._createkeyusecase.datetime") as mocked_datetime:
            mocked_datetime.now.return_value = fixed_now
            result = await use_case_with_max_expiration.execute(default_command)

        # Assert
        assert isinstance(result, CreateKeyUseCaseSuccess)
        mock_key_repository.create_key.assert_awaited_once_with(user_id=1, name="my-key", expire=fixed_now + timedelta(days=10))

    @pytest.mark.asyncio
    async def test_should_create_key_when_expiration_is_within_max_days(self, use_case_with_max_expiration, mock_key_repository, created_key):
        # Arrange
        expire = datetime(2030, 1, 5, tzinfo=UTC)
        command = CreateKeyCommand(authenticated_user_id=1, user_id=1, name="my-key", expire=expire)
        mock_key_repository.create_key.return_value = created_key
        fixed_now = datetime(2030, 1, 1, tzinfo=UTC)

        # Act
        with patch("api.use_cases.admin.keys._createkeyusecase.datetime") as mocked_datetime:
            mocked_datetime.now.return_value = fixed_now
            result = await use_case_with_max_expiration.execute(command)

        # Assert
        assert isinstance(result, CreateKeyUseCaseSuccess)
        mock_key_repository.create_key.assert_awaited_once_with(user_id=1, name="my-key", expire=expire)

    @pytest.mark.asyncio
    async def test_should_return_key_expiration_invalid_error_when_expiration_exceeds_max_days(
        self, use_case_with_max_expiration, mock_key_repository
    ):
        # Arrange
        command = CreateKeyCommand(authenticated_user_id=1, user_id=1, name="my-key", expire=datetime(2030, 2, 1, tzinfo=UTC))
        fixed_now = datetime(2030, 1, 1, tzinfo=UTC)

        # Act
        with patch("api.use_cases.admin.keys._createkeyusecase.datetime") as mocked_datetime:
            mocked_datetime.now.return_value = fixed_now
            result = await use_case_with_max_expiration.execute(command)

        # Assert
        assert isinstance(result, KeyExpirationInvalidError)
        assert result.max_expiration_days == 10
        mock_key_repository.create_key.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_key_name_reserved_error(self, use_case, mock_key_repository):
        # Arrange
        command = CreateKeyCommand(authenticated_user_id=1, user_id=1, name=SYSTEM_PLAYGROUND_KEY_NAME, expire=None)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, KeyNameReservedError)
        assert result.name == SYSTEM_PLAYGROUND_KEY_NAME
        mock_key_repository.create_key.assert_not_awaited()
