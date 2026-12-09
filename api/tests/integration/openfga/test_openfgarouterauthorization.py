import pytest

from api.infrastructure.openfga._openfgarouterauthorization import OpenFgaRouterAuthorization

NON_ADMIN_ID = 2
ROUTER_ID = 1
CHECKS = [
    pytest.param(lambda authorization, user_id: authorization.can_create_router(user_id=user_id), id="can_create_router"),
    pytest.param(lambda authorization, user_id: authorization.can_read_router(user_id=user_id), id="can_read_router"),
    pytest.param(lambda authorization, user_id: authorization.can_update_router(user_id=user_id, router_id=ROUTER_ID), id="can_update_router"),
    pytest.param(lambda authorization, user_id: authorization.can_delete_router(user_id=user_id, router_id=ROUTER_ID), id="can_delete_router"),
]


@pytest.fixture
def router_authorization(authorization_client) -> OpenFgaRouterAuthorization:
    return OpenFgaRouterAuthorization(openfga_client=authorization_client)


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
async def test_should_allow_when_the_user_is_platform_admin(router_authorization, platform_admin_id, check):
    # Act
    allowed = await check(router_authorization, platform_admin_id)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.usefixtures("platform_admin_id")
async def test_should_deny_when_the_user_is_not_platform_admin(router_authorization, check):
    # Act
    allowed = await check(router_authorization, NON_ADMIN_ID)

    # Assert
    assert allowed is False
