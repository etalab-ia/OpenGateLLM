from unittest.mock import create_autospec

import pytest

from api.domain.authorization import AuthorizationClient
from api.domain.authorization.entities import AuthorizationObject, PlatformRelation
from api.infrastructure.openfga._openfgarouterauthorization import OpenFgaRouterAuthorization

USER_ID = 1
ROUTER_ID = 2
USER = AuthorizationObject.user(USER_ID)
PLATFORM = AuthorizationObject.platform()
CHECKS = [
    pytest.param(
        lambda authorization: authorization.can_create_router(user_id=USER_ID),
        PlatformRelation.CAN_CREATE_ROUTER,
        PLATFORM,
        id="can_create_router",
    ),
    pytest.param(
        lambda authorization: authorization.can_delete_router(user_id=USER_ID, router_id=ROUTER_ID),
        PlatformRelation.CAN_DELETE_ROUTER,
        PLATFORM,
        id="can_delete_router",
    ),
    pytest.param(
        lambda authorization: authorization.can_read_router(user_id=USER_ID),
        PlatformRelation.CAN_READ_ROUTER,
        PLATFORM,
        id="can_read_router",
    ),
    pytest.param(
        lambda authorization: authorization.can_update_router(user_id=USER_ID, router_id=ROUTER_ID),
        PlatformRelation.CAN_UPDATE_ROUTER,
        PLATFORM,
        id="can_update_router",
    ),
]


@pytest.fixture
def mock_authorization_client():
    return create_autospec(AuthorizationClient, instance=True, spec_set=True)


@pytest.fixture
def router_authorization(mock_authorization_client) -> OpenFgaRouterAuthorization:
    return OpenFgaRouterAuthorization(openfga_client=mock_authorization_client)


@pytest.mark.asyncio
@pytest.mark.parametrize(("check", "expected_relation", "expected_object"), CHECKS)
async def test_should_check_the_expected_relation_when_called(
    router_authorization, mock_authorization_client, check, expected_relation, expected_object
):
    # Act
    await check(router_authorization)

    # Assert
    mock_authorization_client.check.assert_awaited_once_with(subject=USER, relation=expected_relation, object=expected_object)
