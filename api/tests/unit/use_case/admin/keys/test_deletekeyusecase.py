from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain.key import KeyAuthorization, KeyRepository
from api.domain.key.entities import Key
from api.domain.key.errors import KeyNotFoundError, UserCannotDeleteKeyError
from api.use_cases.admin.keys import DeleteKeyCommand, DeleteKeyUseCase, DeleteKeyUseCaseSuccess


@pytest.fixture
def mock_key_repository():
    return create_autospec(KeyRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_key_authorization():
    authorization = create_autospec(KeyAuthorization, instance=True, spec_set=True)
    authorization.can_delete_key.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_key_repository, mock_key_authorization):
    return DeleteKeyUseCase(key_repository=mock_key_repository, key_authorization=mock_key_authorization)


class TestDeleteKeyUseCase:
    @pytest.mark.asyncio
    async def test_should_return_deleted_key_when_the_user_is_allowed_and_the_key_exists(self, use_case, mock_key_repository, mock_key_authorization):
        # Arrange
        key = Key(
            id=42,
            name="my-key",
            user_id=1,
            value="sk-masked...value",
            expires=None,
            created=datetime(2030, 1, 1, tzinfo=UTC),
        )
        mock_key_repository.delete_key.return_value = key
        command = DeleteKeyCommand(authenticated_user_id=7, key_id=42)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, DeleteKeyUseCaseSuccess)
        assert result.key == key
        mock_key_repository.delete_key.assert_awaited_once_with(key_id=42, user_id=None)
        mock_key_authorization.can_delete_key.assert_awaited_once_with(user_id=7, key_id=42)

    @pytest.mark.asyncio
    async def test_should_return_error_without_any_lookup_when_the_user_is_not_allowed(self, use_case, mock_key_repository, mock_key_authorization):
        # Arrange
        mock_key_authorization.can_delete_key.return_value = False
        command = DeleteKeyCommand(authenticated_user_id=7, key_id=42)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UserCannotDeleteKeyError(user_id=7)
        mock_key_repository.delete_key.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_key_not_found_error_when_key_does_not_exist(self, use_case, mock_key_repository):
        # Arrange
        mock_key_repository.delete_key.return_value = KeyNotFoundError(id=99)
        command = DeleteKeyCommand(authenticated_user_id=7, key_id=99)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, KeyNotFoundError)
        assert result.id == 99
        mock_key_repository.delete_key.assert_awaited_once_with(key_id=99, user_id=None)

    @pytest.mark.asyncio
    async def test_should_delete_only_a_key_of_the_user_without_any_permission_when_user_id_is_the_authenticated_user(
        self, use_case, mock_key_repository, mock_key_authorization
    ):
        # Arrange
        mock_key_authorization.can_delete_key.return_value = False
        key = Key(
            id=42,
            name="my-key",
            user_id=1,
            value="sk-masked...value",
            expires=None,
            created=datetime(2030, 1, 1, tzinfo=UTC),
        )
        mock_key_repository.delete_key.return_value = key
        command = DeleteKeyCommand(authenticated_user_id=1, key_id=42, user_id=1)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, DeleteKeyUseCaseSuccess)
        assert result.key == key
        mock_key_repository.delete_key.assert_awaited_once_with(key_id=42, user_id=1)
        mock_key_authorization.can_delete_key.assert_not_awaited()
