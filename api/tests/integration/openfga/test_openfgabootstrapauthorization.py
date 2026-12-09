import pytest

from api.domain.authorization.entities import AuthorizationObject, PlatformRelation
from api.infrastructure.openfga import OpenFgaBootstrapAuthorization

USER_ID = 1


@pytest.fixture
def bootstrap_authorization(authorization_client) -> OpenFgaBootstrapAuthorization:
    return OpenFgaBootstrapAuthorization(openfga_client=authorization_client)


@pytest.mark.asyncio(loop_scope="session")
async def test_should_make_the_user_platform_admin_when_granting(bootstrap_authorization, authorization_client):
    # Act
    await bootstrap_authorization.grant_platform_admin(user_id=USER_ID)

    # Assert
    assert await authorization_client.check(AuthorizationObject.user(USER_ID), PlatformRelation.ADMIN, AuthorizationObject.platform())


@pytest.mark.asyncio(loop_scope="session")
async def test_should_not_raise_when_granting_a_user_who_is_already_platform_admin(bootstrap_authorization, authorization_client, platform_admin_id):
    # Act
    await bootstrap_authorization.grant_platform_admin(user_id=platform_admin_id)

    # Assert
    assert await authorization_client.check(AuthorizationObject.user(platform_admin_id), PlatformRelation.ADMIN, AuthorizationObject.platform())
