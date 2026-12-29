from openfga_sdk.client import OpenFgaClient
from openfga_sdk.client.models import ClientTuple
from openfga_sdk.exceptions import ValidationException
from openfga_sdk.models import ReadRequestTupleKey
import pytest

from api.domain.authorization.entities import AuthorizationObject, OrganizationRelation, PlatformRelation, RelationTuple

USER = AuthorizationObject.user(1)
PLATFORM = AuthorizationObject.platform()
USER_IS_PLATFORM_ADMIN = RelationTuple(subject=USER, relation=PlatformRelation.ADMIN, object=PLATFORM)


def platform_admin(user_id: int) -> RelationTuple:
    return RelationTuple(subject=AuthorizationObject.user(user_id), relation=PlatformRelation.ADMIN, object=PLATFORM)


async def write_user_is_platform_admin(openfga_client: OpenFgaClient) -> None:
    await openfga_client.write_tuples([ClientTuple(user="user:1", relation="admin", object="platform:api")])


async def read_stored_relations(openfga_client: OpenFgaClient) -> list[tuple[str, str, str]]:
    response = await openfga_client.read(ReadRequestTupleKey(), options={"page_size": 100})
    return [(stored.key.user, stored.key.relation, stored.key.object) for stored in response.tuples]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_raise_when_openfga_fails_during_a_check(authorization_client):
    # Act / Assert
    with pytest.raises(ValidationException):
        await authorization_client.check(USER, PlatformRelation.CAN_CREATE_ORGANIZATION, AuthorizationObject.organization(1))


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


@pytest.mark.asyncio(loop_scope="session")
async def test_should_hold_exactly_the_result_when_writing_and_deleting(openfga_client, authorization_client):
    # Arrange
    await write_user_is_platform_admin(openfga_client)

    # Act
    await authorization_client.write_and_delete_relations(writes=[platform_admin(2), platform_admin(3)], deletes=[USER_IS_PLATFORM_ADMIN])

    # Assert
    assert sorted(await read_stored_relations(openfga_client)) == [("user:2", "admin", "platform:api"), ("user:3", "admin", "platform:api")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_ignore_existing_writes_and_missing_deletes_when_writing_and_deleting(openfga_client, authorization_client):
    # Arrange
    await write_user_is_platform_admin(openfga_client)

    # Act
    await authorization_client.write_and_delete_relations(writes=[USER_IS_PLATFORM_ADMIN, platform_admin(2)], deletes=[platform_admin(3)])

    # Assert
    assert sorted(await read_stored_relations(openfga_client)) == [("user:1", "admin", "platform:api"), ("user:2", "admin", "platform:api")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_write_and_delete_nothing_when_one_tuple_is_invalid(openfga_client, authorization_client):
    # Arrange
    await write_user_is_platform_admin(openfga_client)
    invalid_tuple = RelationTuple(subject=USER, relation=PlatformRelation.CAN_CREATE_USER, object=AuthorizationObject.organization(1))

    # Act / Assert
    with pytest.raises(ValidationException):
        await authorization_client.write_and_delete_relations(writes=[platform_admin(2), invalid_tuple], deletes=[USER_IS_PLATFORM_ADMIN])
    assert await read_stored_relations(openfga_client) == [("user:1", "admin", "platform:api")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_write_and_delete_when_the_request_holds_as_many_tuples_as_the_limit(openfga_client, authorization_client):
    # Act
    await authorization_client.write_and_delete_relations(
        writes=[platform_admin(user_id) for user_id in range(60)], deletes=[platform_admin(user_id) for user_id in range(60, 100)]
    )

    # Assert
    assert len(await read_stored_relations(openfga_client)) == 60


@pytest.mark.asyncio(loop_scope="session")
async def test_should_raise_before_calling_openfga_when_the_request_holds_more_tuples_than_the_limit(openfga_client, authorization_client):
    # Act / Assert
    with pytest.raises(ValueError):
        await authorization_client.write_and_delete_relations(
            writes=[platform_admin(user_id) for user_id in range(60)], deletes=[platform_admin(user_id) for user_id in range(60, 101)]
        )
    assert await read_stored_relations(openfga_client) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_not_raise_when_writing_and_deleting_nothing(openfga_client, authorization_client):
    # Act
    await authorization_client.write_and_delete_relations(writes=[], deletes=[])

    # Assert
    assert await read_stored_relations(openfga_client) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_return_every_tuple_of_the_object_when_reading_relations_over_several_pages(openfga_client, authorization_client):
    # Arrange
    admins = [platform_admin(user_id) for user_id in range(150)]
    for start in range(0, len(admins), 100):
        await openfga_client.write_tuples(
            [ClientTuple(user=f"user:{user_id}", relation="admin", object="platform:api") for user_id in range(start, min(start + 100, len(admins)))]
        )
    await openfga_client.write_tuples([ClientTuple(user="user:1", relation="user", object="organization:1")])

    # Act
    relation_tuples = await authorization_client.read_relations(PLATFORM)

    # Assert
    assert len(relation_tuples) == len(admins)
    assert set(relation_tuples) == set(admins)


@pytest.mark.asyncio(loop_scope="session")
async def test_should_return_only_the_tuples_of_the_relation_when_reading_relations_with_a_relation(openfga_client, authorization_client):
    # Arrange
    organization = AuthorizationObject.organization(1)
    await openfga_client.write_tuples(
        [
            ClientTuple(user="platform:api", relation="platform", object="organization:1"),
            ClientTuple(user="user:1", relation="user", object="organization:1"),
        ]
    )

    # Act
    relation_tuples = await authorization_client.read_relations(organization, relation=OrganizationRelation.USER)

    # Assert
    assert relation_tuples == [RelationTuple(subject=USER, relation=OrganizationRelation.USER, object=organization)]
