import pytest

from api.infrastructure.openfga import OpenFgaProviderAuthorization
from api.infrastructure.openfga._openfgarouterauthorization import OpenFgaRouterAuthorization

NON_ADMIN_ID = 2
ROUTER_ID = 1
CHECKS = [
    pytest.param(lambda authorization, user_id: authorization.can_read_provider(user_id=user_id), id="can_read_provider"),
    pytest.param(lambda authorization, user_id: authorization.can_update_provider(user_id=user_id, router_id=ROUTER_ID), id="can_update_provider"),
]


@pytest.fixture
def provider_authorization(authorization_client) -> OpenFgaProviderAuthorization:
    return OpenFgaProviderAuthorization(router_authorization=OpenFgaRouterAuthorization(openfga_client=authorization_client))


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
async def test_should_allow_when_the_user_is_platform_admin(provider_authorization, platform_admin_id, check):
    # Act
    allowed = await check(provider_authorization, platform_admin_id)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.usefixtures("platform_admin_id")
async def test_should_deny_when_the_user_is_not_platform_admin(provider_authorization, check):
    # Act
    allowed = await check(provider_authorization, NON_ADMIN_ID)

    # Assert
    assert allowed is False
