from unittest.mock import create_autospec

import pytest

from api.domain.authorization import AuthorizationClient
from api.domain.authorization.entities import AuthorizationObject, PlatformRelation
from api.infrastructure.openfga import OpenFgaUserAuthorization

USER_ID = 1
TARGET_USER_ID = 2
ORGANIZATION_ID = 3
USER = AuthorizationObject.user(USER_ID)
PLATFORM = AuthorizationObject.platform()
CHECKS = [
    pytest.param(
        lambda authorization: authorization.can_create_user(user_id=USER_ID, organization_id=ORGANIZATION_ID),
        PlatformRelation.CAN_CREATE_USER,
        PLATFORM,
        id="can_create_user",
    ),
    pytest.param(
        lambda authorization: authorization.can_delete_user(user_id=USER_ID, target_user_id=TARGET_USER_ID),
        PlatformRelation.CAN_DELETE_USER,
        PLATFORM,
        id="can_delete_user",
    ),
    pytest.param(
        lambda authorization: authorization.can_read_users(user_id=USER_ID),
        PlatformRelation.CAN_READ_USER,
        PLATFORM,
        id="can_read_users",
    ),
    pytest.param(
        lambda authorization: authorization.can_read_user(user_id=USER_ID, target_user_id=TARGET_USER_ID),
        PlatformRelation.CAN_READ_USER,
        PLATFORM,
        id="can_read_user",
    ),
    pytest.param(
        lambda authorization: authorization.can_update_user(user_id=USER_ID, target_user_id=TARGET_USER_ID),
        PlatformRelation.CAN_UPDATE_USER,
        PLATFORM,
        id="can_update_user",
    ),
]


@pytest.fixture
def mock_authorization_client():
    return create_autospec(AuthorizationClient, instance=True, spec_set=True)


@pytest.fixture
def user_authorization(mock_authorization_client) -> OpenFgaUserAuthorization:
    return OpenFgaUserAuthorization(openfga_client=mock_authorization_client)


@pytest.mark.asyncio
@pytest.mark.parametrize(("check", "expected_relation", "expected_object"), CHECKS)
async def test_should_check_the_expected_relation_when_called(
    user_authorization, mock_authorization_client, check, expected_relation, expected_object
):
    # Act
    await check(user_authorization)

    # Assert
    mock_authorization_client.check.assert_awaited_once_with(subject=USER, relation=expected_relation, object=expected_object)
