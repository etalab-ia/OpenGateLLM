from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.key import KeyAuthorization, KeyRepository
from api.domain.key.entities import Key
from api.domain.key.errors import KeyNotFoundError, UserCannotReadKeyError
from api.use_cases.admin.keys import GetOneKeyCommand, GetOneKeyUseCase, GetOneKeyUseCaseSuccess


@pytest.fixture
def mock_key_repository():
    return create_autospec(KeyRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_key_authorization():
    authorization = create_autospec(KeyAuthorization, instance=True, spec_set=True)
    authorization.can_read_key.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_key_repository, mock_key_authorization):
    return GetOneKeyUseCase(key_repository=mock_key_repository, key_authorization=mock_key_authorization)


@pytest.fixture
def key():
    return Key(
        id=42,
        name="my-key",
        user_id=1,
        value="sk-masked...value",
        expires=None,
        created=datetime(2030, 1, 1, tzinfo=UTC),
    )


class TestGetOneKeyUseCase:
    @pytest.mark.asyncio
    async def test_should_return_key_when_the_user_is_allowed_and_the_key_exists(self, use_case, mock_key_repository, mock_key_authorization, key):
        # Arrange
        mock_key_repository.get_key_by_id.return_value = key
        command = GetOneKeyCommand(authenticated_user_id=7, key_id=42)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, GetOneKeyUseCaseSuccess)
        assert result.key == key
        mock_key_repository.get_key_by_id.assert_awaited_once_with(42)
        mock_key_authorization.can_read_key.assert_awaited_once_with(user_id=7, key_id=42)

    @pytest.mark.asyncio
    async def test_should_return_error_without_any_lookup_when_the_user_is_not_allowed(self, use_case, mock_key_repository, mock_key_authorization):
        # Arrange
        mock_key_authorization.can_read_key.return_value = False
        command = GetOneKeyCommand(authenticated_user_id=7, key_id=42)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UserCannotReadKeyError(user_id=7)
        mock_key_repository.get_key_by_id.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_key_without_any_permission_when_the_user_owns_it(self, use_case, mock_key_repository, mock_key_authorization, key):
        # Arrange
        mock_key_authorization.can_read_key.return_value = False
        mock_key_repository.get_key_by_id.return_value = key
        command = GetOneKeyCommand(authenticated_user_id=1, key_id=42, user_id=1)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, GetOneKeyUseCaseSuccess)
        assert result.key == key
        mock_key_repository.get_key_by_id.assert_awaited_once_with(42)
        mock_key_authorization.can_read_key.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_key_not_found_error_when_key_does_not_exist(self, use_case, mock_key_repository):
        # Arrange
        mock_key_repository.get_key_by_id.return_value = KeyNotFoundError(id=99)
        command = GetOneKeyCommand(authenticated_user_id=7, key_id=99)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, KeyNotFoundError)
        assert result.id == 99
        mock_key_repository.get_key_by_id.assert_awaited_once_with(99)

    @pytest.mark.asyncio
    async def test_should_return_key_not_found_error_when_user_id_does_not_match_owner(self, use_case, mock_key_repository, key):
        # Arrange
        mock_key_repository.get_key_by_id.return_value = key
        command = GetOneKeyCommand(authenticated_user_id=99, key_id=42, user_id=99)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, KeyNotFoundError)
        assert result.id == 42
        mock_key_repository.get_key_by_id.assert_awaited_once_with(42)
