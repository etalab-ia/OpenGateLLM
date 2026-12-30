from openfga_sdk.client.models import ClientTuple
import pytest

from api.infrastructure.openfga import OpenFgaKeyAuthorization

NON_ADMIN_ID = 2
KEY_ID = 1
CHECKS = {
    "can_create_key": lambda authorization, user_id: authorization.can_create_key(user_id=user_id),
    "can_read_keys": lambda authorization, user_id: authorization.can_read_keys(user_id=user_id),
    "can_read_key": lambda authorization, user_id: authorization.can_read_key(user_id=user_id, key_id=KEY_ID),
    "can_delete_key": lambda authorization, user_id: authorization.can_delete_key(user_id=user_id, key_id=KEY_ID),
}


@pytest.fixture
def key_authorization(authorization_client) -> OpenFgaKeyAuthorization:
    return OpenFgaKeyAuthorization(openfga_client=authorization_client)


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
async def test_should_allow_when_the_user_is_platform_admin(key_authorization, platform_admin_id, check):
    # Act
    allowed = await CHECKS[check](key_authorization, platform_admin_id)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.usefixtures("platform_admin_id")
async def test_should_deny_when_the_user_is_not_platform_admin(key_authorization, check):
    # Act
    allowed = await CHECKS[check](key_authorization, NON_ADMIN_ID)

    # Assert
    assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    "relation,allowed_checks",
    [("can_read_key", {"can_read_keys", "can_read_key"}), ("can_delete_key", {"can_delete_key"})],
)
async def test_should_allow_only_the_granted_action_when_the_user_holds_one_permission(key_authorization, openfga_client, relation, allowed_checks):
    # Arrange
    await openfga_client.write_tuples([ClientTuple(user=f"user:{NON_ADMIN_ID}", relation=relation, object="platform:api")])

    # Act
    allowed = {name for name, check in CHECKS.items() if await check(key_authorization, NON_ADMIN_ID)}

    # Assert
    assert allowed == allowed_checks
