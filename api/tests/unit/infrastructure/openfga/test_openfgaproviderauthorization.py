from unittest.mock import create_autospec

import pytest

from api.domain.router import RouterAuthorization
from api.infrastructure.openfga import OpenFgaProviderAuthorization

USER_ID = 1
ROUTER_ID = 2


@pytest.fixture
def mock_router_authorization():
    return create_autospec(RouterAuthorization, instance=True, spec_set=True)


@pytest.fixture
def provider_authorization(mock_router_authorization) -> OpenFgaProviderAuthorization:
    return OpenFgaProviderAuthorization(router_authorization=mock_router_authorization)


@pytest.mark.asyncio
async def test_should_delegate_to_can_read_router_when_can_read_provider_is_called(provider_authorization, mock_router_authorization):
    # Act
    await provider_authorization.can_read_provider(user_id=USER_ID)

    # Assert
    mock_router_authorization.can_read_router.assert_awaited_once_with(user_id=USER_ID)


@pytest.mark.asyncio
async def test_should_delegate_to_can_update_router_when_can_update_provider_is_called(provider_authorization, mock_router_authorization):
    # Act
    await provider_authorization.can_update_provider(user_id=USER_ID, router_id=ROUTER_ID)

    # Assert
    mock_router_authorization.can_update_router.assert_awaited_once_with(user_id=USER_ID, router_id=ROUTER_ID)
