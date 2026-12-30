from unittest.mock import create_autospec

import pytest

from api.domain.user import UserAuthorization
from api.domain.user.entities import PlatformAccess, PlatformPermission, UserPriority
from api.domain.user.views import AuthenticatedUserView, MeView
from api.use_cases.me import GetMeCommand, GetMeUseCase, GetMeUseCaseSuccess


@pytest.fixture
def mock_user_authorization():
    authorization = create_autospec(UserAuthorization, instance=True, spec_set=True)
    authorization.get_platform_access.return_value = PlatformAccess(permissions=frozenset({PlatformPermission.CAN_READ_USER}))
    return authorization


@pytest.fixture
def use_case(mock_user_authorization):
    return GetMeUseCase(user_authorization=mock_user_authorization)


@pytest.fixture
def authenticated_user():
    return AuthenticatedUserView(
        id=42,
        email="alice@example.com",
        name="Alice",
        organization_id=7,
        policies=[],
        expires=None,
        priority=UserPriority(),
    )


class TestGetMeUseCase:
    @pytest.mark.asyncio
    async def test_should_return_the_authenticated_user_with_their_platform_access(self, use_case, mock_user_authorization, authenticated_user):
        # Arrange
        command = GetMeCommand(authenticated_user=authenticated_user)

        # Act
        result = await use_case.execute(command)

        # Assert
        assert result == GetMeUseCaseSuccess(
            me=MeView(
                id=42,
                email="alice@example.com",
                name="Alice",
                organization_id=7,
                is_admin=False,
                permissions=frozenset({PlatformPermission.CAN_READ_USER}),
                expires=None,
            )
        )
        mock_user_authorization.get_platform_access.assert_awaited_once_with(user_id=42)
