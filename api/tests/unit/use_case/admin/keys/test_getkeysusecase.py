from unittest.mock import create_autospec

import pytest

from api.domain import EntitiesPage, SortField, SortOrder
from api.domain.key import KeyAuthorization, KeyRepository
from api.domain.key.entities import KeyStatus
from api.domain.key.errors import UserCannotReadKeysError
from api.tests.unit.use_case.factories import KeyFactory
from api.use_cases.admin.keys import GetKeysCommand, GetKeysUseCase, GetKeysUseCaseSuccess


@pytest.fixture
def mock_key_repository():
    return create_autospec(KeyRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_key_authorization():
    authorization = create_autospec(KeyAuthorization, instance=True, spec_set=True)
    authorization.can_read_keys.return_value = True
    return authorization


@pytest.fixture
def use_case(mock_key_repository, mock_key_authorization):
    return GetKeysUseCase(key_repository=mock_key_repository, key_authorization=mock_key_authorization)


class TestGetKeysUseCase:
    @pytest.mark.asyncio
    async def test_should_return_keys_page_without_any_permission_when_the_user_lists_their_own_keys(
        self, use_case, mock_key_repository, mock_key_authorization
    ):
        # Arrange
        mock_key_authorization.can_read_keys.return_value = False
        key = KeyFactory(id=1, name="my-key", user_id=42)
        mock_key_repository.get_keys_page.return_value = EntitiesPage(total=1, data=[key])
        command = GetKeysCommand(
            authenticated_user_id=42,
            user_id=42,
            offset=0,
            limit=10,
            sort_by=SortField.ID,
            sort_order=SortOrder.ASC,
        )

        # Act
        result = await use_case.execute(command)

        # Assert
        assert isinstance(result, GetKeysUseCaseSuccess)
        assert result.key_page.total == 1
        assert result.key_page.data == [key]
        mock_key_repository.get_keys_page.assert_awaited_once_with(
            user_id=42,
            limit=10,
            offset=0,
            sort_by=SortField.ID,
            sort_order=SortOrder.ASC,
            status=None,
        )
        mock_key_authorization.can_read_keys.assert_not_awaited()

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user_id", [42, None])
    async def test_should_return_keys_page_when_the_user_is_allowed_to_list_the_keys_of_others(
        self, use_case, mock_key_repository, mock_key_authorization, user_id
    ):
        # Arrange
        key_page = EntitiesPage(total=1, data=[KeyFactory(user_id=42)])
        mock_key_repository.get_keys_page.return_value = key_page
        command = GetKeysCommand(
            authenticated_user_id=7,
            user_id=user_id,
            offset=0,
            limit=10,
            sort_by=SortField.ID,
            sort_order=SortOrder.ASC,
        )

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == GetKeysUseCaseSuccess(key_page=key_page)
        mock_key_authorization.can_read_keys.assert_awaited_once_with(user_id=7)
        assert mock_key_repository.get_keys_page.await_args.kwargs["user_id"] == user_id

    @pytest.mark.asyncio
    @pytest.mark.parametrize("user_id", [42, None])
    async def test_should_return_error_without_any_lookup_when_the_user_is_not_allowed(
        self, use_case, mock_key_repository, mock_key_authorization, user_id
    ):
        # Arrange
        mock_key_authorization.can_read_keys.return_value = False
        command = GetKeysCommand(
            authenticated_user_id=7,
            user_id=user_id,
            offset=0,
            limit=10,
            sort_by=SortField.ID,
            sort_order=SortOrder.ASC,
        )

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == UserCannotReadKeysError(user_id=7)
        mock_key_repository.get_keys_page.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_forward_status_to_the_repository(self, use_case, mock_key_repository):
        # Arrange
        mock_key_repository.get_keys_page.return_value = EntitiesPage(total=0, data=[])
        command = GetKeysCommand(
            authenticated_user_id=42,
            user_id=42,
            offset=0,
            limit=10,
            sort_by=SortField.ID,
            sort_order=SortOrder.ASC,
            status=KeyStatus.ACTIVE,
        )

        # Act
        await use_case.execute(command)

        # Assert
        assert mock_key_repository.get_keys_page.await_args.kwargs["status"] is KeyStatus.ACTIVE
