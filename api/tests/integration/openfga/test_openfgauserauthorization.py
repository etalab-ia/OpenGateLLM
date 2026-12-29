from openfga_sdk.client.models import ClientTuple
from openfga_sdk.models import ReadRequestTupleKey
import pytest

from api.domain.authorization.entities import AuthorizationObject, PlatformRelation
from api.domain.user.entities import PlatformAccess, PlatformPermission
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


async def read_platform_relations(openfga_client, user_id: int) -> set[str]:
    response = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user_id}", object="platform:api"))
    return {stored.key.relation for stored in response.tuples}


def test_should_list_exactly_the_platform_relations_assignable_to_a_user_admin_excepted(openfga_model):
    # Arrange
    platform = next(type_definition for type_definition in openfga_model["type_definitions"] if type_definition["type"] == "platform")
    assignable_relations = {
        relation
        for relation, metadata in platform["metadata"]["relations"].items()
        if {"type": "user"} in metadata.get("directly_related_user_types", []) and relation != PlatformRelation.ADMIN
    }

    # Assert
    assert {permission.value for permission in PlatformPermission} == assignable_relations


@pytest.mark.asyncio(loop_scope="session")
async def test_should_be_platform_admin_when_the_user_holds_admin(user_authorization, platform_admin_id):
    # Act / Assert
    assert await user_authorization.is_platform_admin(user_id=platform_admin_id) is True
    assert await user_authorization.is_platform_admin(user_id=NON_ADMIN_ID) is False


@pytest.mark.asyncio(loop_scope="session")
async def test_should_hold_exactly_the_permissions_when_changing_an_admin_to_permissions(user_authorization, openfga_client, platform_admin_id):
    # Act
    await user_authorization.change_platform_access(
        user_id=platform_admin_id, access=PlatformAccess(permissions=frozenset({PlatformPermission.CAN_READ_USER}))
    )

    # Assert
    assert await read_platform_relations(openfga_client, platform_admin_id) == {"can_read_user"}


@pytest.mark.asyncio(loop_scope="session")
async def test_should_hold_only_admin_when_changing_permissions_to_admin(user_authorization, openfga_client):
    # Arrange
    await openfga_client.write_tuples([ClientTuple(user=f"user:{NON_ADMIN_ID}", relation="can_read_user", object="platform:api")])

    # Act
    await user_authorization.change_platform_access(user_id=NON_ADMIN_ID, access=PlatformAccess(is_admin=True))

    # Assert
    assert await read_platform_relations(openfga_client, NON_ADMIN_ID) == {"admin"}


@pytest.mark.asyncio(loop_scope="session")
async def test_should_hold_nothing_when_changing_to_no_access(user_authorization, openfga_client, platform_admin_id):
    # Act
    await user_authorization.change_platform_access(user_id=platform_admin_id, access=PlatformAccess())

    # Assert
    assert await read_platform_relations(openfga_client, platform_admin_id) == set()


@pytest.mark.asyncio(loop_scope="session")
async def test_should_hold_nothing_when_changing_admin_and_permissions_to_no_access(user_authorization, openfga_client):
    # Arrange
    await openfga_client.write_tuples(
        [
            ClientTuple(user=f"user:{NON_ADMIN_ID}", relation="admin", object="platform:api"),
            ClientTuple(user=f"user:{NON_ADMIN_ID}", relation="can_read_user", object="platform:api"),
            ClientTuple(user=f"user:{NON_ADMIN_ID}", relation="can_delete_organization", object="platform:api"),
        ]
    )

    # Act
    await user_authorization.change_platform_access(user_id=NON_ADMIN_ID, access=PlatformAccess())

    # Assert
    assert await read_platform_relations(openfga_client, NON_ADMIN_ID) == set()


@pytest.mark.asyncio(loop_scope="session")
async def test_should_not_raise_when_changing_a_user_without_tuple_to_no_access(user_authorization, openfga_client):
    # Act
    await user_authorization.change_platform_access(user_id=NON_ADMIN_ID, access=PlatformAccess())

    # Assert
    assert await read_platform_relations(openfga_client, NON_ADMIN_ID) == set()


@pytest.mark.asyncio(loop_scope="session")
async def test_should_return_the_access_of_each_user_holding_a_tuple_when_getting_platform_accesses(
    user_authorization, openfga_client, platform_admin_id
):
    # Arrange
    await openfga_client.write_tuples(
        [
            ClientTuple(user=f"user:{NON_ADMIN_ID}", relation="can_read_user", object="platform:api"),
            ClientTuple(user=f"user:{NON_ADMIN_ID}", relation="can_create_router", object="platform:api"),
        ]
    )

    # Act
    accesses = await user_authorization.get_platform_accesses()

    # Assert
    assert accesses == {
        platform_admin_id: PlatformAccess(is_admin=True),
        NON_ADMIN_ID: PlatformAccess(permissions=frozenset({PlatformPermission.CAN_READ_USER, PlatformPermission.CAN_CREATE_ROUTER})),
    }


@pytest.mark.asyncio(loop_scope="session")
async def test_should_return_the_access_of_the_user_when_getting_platform_access(user_authorization, openfga_client):
    # Arrange
    await openfga_client.write_tuples([ClientTuple(user=f"user:{NON_ADMIN_ID}", relation="can_read_user", object="platform:api")])

    # Act
    access = await user_authorization.get_platform_access(user_id=NON_ADMIN_ID)

    # Assert
    assert access == PlatformAccess(permissions=frozenset({PlatformPermission.CAN_READ_USER}))


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.usefixtures("platform_admin_id")
async def test_should_return_no_access_when_getting_the_platform_access_of_a_user_without_tuple(user_authorization):
    # Act
    access = await user_authorization.get_platform_access(user_id=NON_ADMIN_ID)

    # Assert
    assert access == PlatformAccess()
