import pytest

from api.domain.authorization.entities import AuthorizationObject, PlatformRelation
from api.infrastructure.openfga import OpenFgaUserAuthorization

NON_ADMIN_ID = 2
CHECKS = [
    pytest.param(lambda authorization, user_id: authorization.can_create_user(user_id=user_id, organization_id=1), id="can_create_user"),
    pytest.param(lambda authorization, user_id: authorization.can_read_users(user_id=user_id), id="can_read_users"),
    pytest.param(lambda authorization, user_id: authorization.can_read_user(user_id=user_id, target_user_id=3), id="can_read_user"),
    pytest.param(lambda authorization, user_id: authorization.can_update_user(user_id=user_id, target_user_id=3), id="can_update_user"),
    pytest.param(lambda authorization, user_id: authorization.can_delete_user(user_id=user_id, target_user_id=3), id="can_delete_user"),
]


@pytest.fixture
def user_authorization(authorization_client) -> OpenFgaUserAuthorization:
    return OpenFgaUserAuthorization(openfga_client=authorization_client)


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
async def test_should_allow_when_the_user_is_platform_admin(user_authorization, platform_admin_id, check):
    # Act
    allowed = await check(user_authorization, platform_admin_id)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.usefixtures("platform_admin_id")
async def test_should_deny_when_the_user_is_not_platform_admin(user_authorization, check):
    # Act
    allowed = await check(user_authorization, NON_ADMIN_ID)

    # Assert
    assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
async def test_should_make_the_user_platform_admin_when_granting(user_authorization, authorization_client):
    # Act
    await user_authorization.grant_platform_admin(user_id=NON_ADMIN_ID)

    # Assert
    assert await authorization_client.check(AuthorizationObject.user(NON_ADMIN_ID), PlatformRelation.ADMIN, AuthorizationObject.platform())


@pytest.mark.asyncio(loop_scope="session")
async def test_should_remove_platform_admin_when_revoking(user_authorization, authorization_client, platform_admin_id):
    # Act
    await user_authorization.revoke_platform_admin(user_id=platform_admin_id)

    # Assert
    assert not await authorization_client.check(AuthorizationObject.user(platform_admin_id), PlatformRelation.ADMIN, AuthorizationObject.platform())


@pytest.mark.asyncio(loop_scope="session")
async def test_should_not_raise_when_revoking_a_user_who_is_not_platform_admin(user_authorization, authorization_client):
    # Act
    await user_authorization.revoke_platform_admin(user_id=NON_ADMIN_ID)

    # Assert
    assert not await authorization_client.check(AuthorizationObject.user(NON_ADMIN_ID), PlatformRelation.ADMIN, AuthorizationObject.platform())
