from unittest.mock import create_autospec

import pytest

from api.domain.authorization import AuthorizationClient
from api.domain.authorization.entities import AuthorizationObject, PlatformRelation
from api.infrastructure.openfga import OpenFgaRoleAuthorization

USER_ID = 1
ROLE_ID = 2
USER = AuthorizationObject.user(USER_ID)
PLATFORM = AuthorizationObject.platform()
CHECKS = [
    pytest.param(
        lambda authorization: authorization.can_create_role(user_id=USER_ID),
        PlatformRelation.CAN_CREATE_ROLE,
        PLATFORM,
        id="can_create_role",
    ),
    pytest.param(
        lambda authorization: authorization.can_read_roles(user_id=USER_ID),
        PlatformRelation.CAN_READ_ROLE,
        PLATFORM,
        id="can_read_roles",
    ),
    pytest.param(
        lambda authorization: authorization.can_read_role(user_id=USER_ID, role_id=ROLE_ID),
        PlatformRelation.CAN_READ_ROLE,
        PLATFORM,
        id="can_read_role",
    ),
    pytest.param(
        lambda authorization: authorization.can_update_role(user_id=USER_ID, role_id=ROLE_ID),
        PlatformRelation.CAN_UPDATE_ROLE,
        PLATFORM,
        id="can_update_role",
    ),
    pytest.param(
        lambda authorization: authorization.can_delete_role(user_id=USER_ID, role_id=ROLE_ID),
        PlatformRelation.CAN_DELETE_ROLE,
        PLATFORM,
        id="can_delete_role",
    ),
]


@pytest.fixture
def mock_authorization_client():
    return create_autospec(AuthorizationClient, instance=True, spec_set=True)


@pytest.fixture
def role_authorization(mock_authorization_client) -> OpenFgaRoleAuthorization:
    return OpenFgaRoleAuthorization(openfga_client=mock_authorization_client)


@pytest.mark.asyncio
@pytest.mark.parametrize(("check", "expected_relation", "expected_object"), CHECKS)
async def test_should_check_the_expected_relation_when_called(
    role_authorization, mock_authorization_client, check, expected_relation, expected_object
):
    # Act
    await check(role_authorization)

    # Assert
    mock_authorization_client.check.assert_awaited_once_with(subject=USER, relation=expected_relation, object=expected_object)
