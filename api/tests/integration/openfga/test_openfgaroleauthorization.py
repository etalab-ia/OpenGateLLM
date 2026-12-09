import pytest

from api.infrastructure.openfga import OpenFgaRoleAuthorization

NON_ADMIN_ID = 2
ROLE_ID = 1
CHECKS = [
    pytest.param(lambda authorization, user_id: authorization.can_create_role(user_id=user_id), id="can_create_role"),
    pytest.param(lambda authorization, user_id: authorization.can_read_roles(user_id=user_id), id="can_read_roles"),
    pytest.param(lambda authorization, user_id: authorization.can_read_role(user_id=user_id, role_id=ROLE_ID), id="can_read_role"),
    pytest.param(lambda authorization, user_id: authorization.can_update_role(user_id=user_id, role_id=ROLE_ID), id="can_update_role"),
    pytest.param(lambda authorization, user_id: authorization.can_delete_role(user_id=user_id, role_id=ROLE_ID), id="can_delete_role"),
]


@pytest.fixture
def role_authorization(authorization_client) -> OpenFgaRoleAuthorization:
    return OpenFgaRoleAuthorization(openfga_client=authorization_client)


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
async def test_should_allow_when_the_user_is_platform_admin(role_authorization, platform_admin_id, check):
    # Act
    allowed = await check(role_authorization, platform_admin_id)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.usefixtures("platform_admin_id")
async def test_should_deny_when_the_user_is_not_platform_admin(role_authorization, check):
    # Act
    allowed = await check(role_authorization, NON_ADMIN_ID)

    # Assert
    assert allowed is False
