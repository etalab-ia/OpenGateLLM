from openfga_sdk.client import OpenFgaClient
from openfga_sdk.client.models import ClientTuple
from openfga_sdk.exceptions import ValidationException
from openfga_sdk.models import ReadRequestTupleKey
import pytest

from api.domain.authorization.entities import AuthorizationObject, PlatformRelation, RelationTuple
from api.infrastructure.openfga import OpenFgaAuthorizationClient

USER = AuthorizationObject.user(1)
PLATFORM = AuthorizationObject.platform()
USER_IS_PLATFORM_ADMIN = RelationTuple(subject=USER, relation=PlatformRelation.ADMIN, object=PLATFORM)


@pytest.fixture
def authorization_client(openfga_client) -> OpenFgaAuthorizationClient:
    return OpenFgaAuthorizationClient(client=openfga_client)


async def write_user_is_platform_admin(openfga_client: OpenFgaClient) -> None:
    await openfga_client.write_tuples([ClientTuple(user="user:1", relation="admin", object="platform:api")])


async def read_stored_relations(openfga_client: OpenFgaClient) -> list[tuple[str, str, str]]:
    response = await openfga_client.read(ReadRequestTupleKey())
    return [(stored.key.user, stored.key.relation, stored.key.object) for stored in response.tuples]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_allow_when_the_relation_is_granted(openfga_client, authorization_client):
    # Arrange
    await write_user_is_platform_admin(openfga_client)

    # Act
    allowed = await authorization_client.check(USER, PlatformRelation.CAN_CREATE_ROUTER, PLATFORM)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
async def test_should_deny_when_the_relation_is_not_granted(authorization_client):
    # Act
    allowed = await authorization_client.check(USER, PlatformRelation.CAN_CREATE_ROUTER, PLATFORM)

    # Assert
    assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
async def test_should_store_the_relation_when_writing(openfga_client, authorization_client):
    # Act
    await authorization_client.write_relation(USER_IS_PLATFORM_ADMIN)

    # Assert
    assert await read_stored_relations(openfga_client) == [("user:1", "admin", "platform:api")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_remove_the_relation_when_deleting(openfga_client, authorization_client):
    # Arrange
    await write_user_is_platform_admin(openfga_client)

    # Act
    await authorization_client.delete_relation(USER_IS_PLATFORM_ADMIN)

    # Assert
    assert await read_stored_relations(openfga_client) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_raise_when_deleting_a_missing_relation(authorization_client):
    # Act / Assert
    with pytest.raises(ValidationException):
        await authorization_client.delete_relation(USER_IS_PLATFORM_ADMIN)


@pytest.mark.asyncio(loop_scope="session")
async def test_should_remove_the_relation_when_deleting_if_exists(openfga_client, authorization_client):
    # Arrange
    await write_user_is_platform_admin(openfga_client)

    # Act
    await authorization_client.delete_relation_if_exists(USER_IS_PLATFORM_ADMIN)

    # Assert
    assert await read_stored_relations(openfga_client) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_not_raise_when_deleting_a_missing_relation_with_if_exists(openfga_client, authorization_client):
    # Act
    await authorization_client.delete_relation_if_exists(USER_IS_PLATFORM_ADMIN)

    # Assert
    assert await read_stored_relations(openfga_client) == []
