from openfga_sdk.client.models import ClientTuple
import pytest
import pytest_asyncio

from api.infrastructure.openfga._openfgaorganizationauthorization import OpenFgaOrganizationAuthorization

NON_ADMIN_ID = 2
ORGANIZATION_ID = 1
CHECKS = [
    pytest.param(lambda authorization, user_id: authorization.can_read_organization(user_id=user_id), id="can_read_organization"),
    pytest.param(lambda authorization, user_id: authorization.can_create_organization(user_id=user_id), id="can_create_organization"),
    pytest.param(
        lambda authorization, user_id: authorization.can_read_my_organization(user_id=user_id, organization_id=ORGANIZATION_ID),
        id="can_read_my_organization",
    ),
    pytest.param(
        lambda authorization, user_id: authorization.can_update_organization(user_id=user_id, organization_id=ORGANIZATION_ID),
        id="can_update_organization",
    ),
    pytest.param(
        lambda authorization, user_id: authorization.can_delete_organization(user_id=user_id, organization_id=ORGANIZATION_ID),
        id="can_delete_organization",
    ),
]


@pytest.fixture
def organization_authorization(authorization_client) -> OpenFgaOrganizationAuthorization:
    return OpenFgaOrganizationAuthorization(openfga_client=authorization_client)


@pytest_asyncio.fixture
async def registered_organization(openfga_client) -> None:
    await openfga_client.write_tuples([ClientTuple(user="platform:api", relation="platform", object=f"organization:{ORGANIZATION_ID}")])


@pytest_asyncio.fixture
async def organization_user_id(openfga_client) -> int:
    await openfga_client.write_tuples([ClientTuple(user=f"user:{NON_ADMIN_ID}", relation="user", object=f"organization:{ORGANIZATION_ID}")])
    return NON_ADMIN_ID


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.usefixtures("registered_organization")
async def test_should_allow_when_the_user_is_platform_admin(organization_authorization, platform_admin_id, check):
    # Act
    allowed = await check(organization_authorization, platform_admin_id)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.usefixtures("registered_organization", "platform_admin_id")
async def test_should_deny_when_the_user_is_not_platform_admin(organization_authorization, check):
    # Act
    allowed = await check(organization_authorization, NON_ADMIN_ID)

    # Assert
    assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
async def test_should_deny_the_platform_admin_when_the_organization_is_not_registered(organization_authorization, platform_admin_id):
    # Act
    allowed = await organization_authorization.can_update_organization(user_id=platform_admin_id, organization_id=ORGANIZATION_ID)

    # Assert
    assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
async def test_should_allow_the_platform_admin_when_registering_the_organization(organization_authorization, platform_admin_id):
    # Act
    await organization_authorization.register_organization(organization_id=ORGANIZATION_ID)

    # Assert
    assert await organization_authorization.can_update_organization(user_id=platform_admin_id, organization_id=ORGANIZATION_ID) is True


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.usefixtures("registered_organization")
async def test_should_deny_the_platform_admin_when_unregistering_the_organization(organization_authorization, platform_admin_id):
    # Act
    await organization_authorization.unregister_organization(organization_id=ORGANIZATION_ID)

    # Assert
    assert await organization_authorization.can_update_organization(user_id=platform_admin_id, organization_id=ORGANIZATION_ID) is False


@pytest.mark.asyncio(loop_scope="session")
async def test_should_allow_the_organization_user_when_reading_their_organization(organization_authorization, organization_user_id):
    # Act
    allowed = await organization_authorization.can_read_my_organization(user_id=organization_user_id, organization_id=ORGANIZATION_ID)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize(
    "check",
    [
        pytest.param(
            lambda authorization, user_id: authorization.can_update_organization(user_id=user_id, organization_id=ORGANIZATION_ID),
            id="can_update_organization",
        ),
        pytest.param(
            lambda authorization, user_id: authorization.can_delete_organization(user_id=user_id, organization_id=ORGANIZATION_ID),
            id="can_delete_organization",
        ),
    ],
)
@pytest.mark.usefixtures("registered_organization")
async def test_should_deny_the_organization_user_when_managing_their_organization(organization_authorization, organization_user_id, check):
    # Act
    allowed = await check(organization_authorization, organization_user_id)

    # Assert
    assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
async def test_should_allow_the_user_when_adding_them_to_the_organization(organization_authorization):
    # Act
    await organization_authorization.add_organization_user(organization_id=ORGANIZATION_ID, user_id=NON_ADMIN_ID)

    # Assert
    assert await organization_authorization.can_read_my_organization(user_id=NON_ADMIN_ID, organization_id=ORGANIZATION_ID) is True


@pytest.mark.asyncio(loop_scope="session")
async def test_should_deny_the_user_when_removing_them_from_the_organization(organization_authorization, organization_user_id):
    # Act
    await organization_authorization.remove_organization_user(organization_id=ORGANIZATION_ID, user_id=organization_user_id)

    # Assert
    assert await organization_authorization.can_read_my_organization(user_id=organization_user_id, organization_id=ORGANIZATION_ID) is False


@pytest.mark.asyncio(loop_scope="session")
async def test_should_not_raise_when_removing_a_user_who_is_not_in_the_organization(organization_authorization):
    # Act
    await organization_authorization.remove_organization_user(organization_id=ORGANIZATION_ID, user_id=NON_ADMIN_ID)

    # Assert
    assert await organization_authorization.can_read_my_organization(user_id=NON_ADMIN_ID, organization_id=ORGANIZATION_ID) is False
