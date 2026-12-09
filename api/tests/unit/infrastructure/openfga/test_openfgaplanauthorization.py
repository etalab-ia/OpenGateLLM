from unittest.mock import create_autospec

import pytest

from api.domain.authorization import AuthorizationClient
from api.domain.authorization.entities import AuthorizationObject, PlatformRelation
from api.infrastructure.openfga import OpenFgaPlanAuthorization

USER_ID = 1
PLAN_ID = 42
USER = AuthorizationObject.user(USER_ID)
PLATFORM = AuthorizationObject.platform()


@pytest.fixture
def mock_authorization_client():
    return create_autospec(AuthorizationClient, instance=True, spec_set=True)


@pytest.fixture
def plan_authorization(mock_authorization_client) -> OpenFgaPlanAuthorization:
    return OpenFgaPlanAuthorization(openfga_client=mock_authorization_client)


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method_name, arguments, expected_relation",
    [
        ("can_create_plan", {}, PlatformRelation.CAN_CREATE_PLAN),
        ("can_read_plans", {}, PlatformRelation.CAN_READ_PLAN),
        ("can_read_plan", {"plan_id": PLAN_ID}, PlatformRelation.CAN_READ_PLAN),
        ("can_update_plan", {"plan_id": PLAN_ID}, PlatformRelation.CAN_UPDATE_PLAN),
        ("can_delete_plan", {"plan_id": PLAN_ID}, PlatformRelation.CAN_DELETE_PLAN),
    ],
)
async def test_should_check_platform_relation_when_calling_plan_method(
    plan_authorization, mock_authorization_client, method_name, arguments, expected_relation
):
    # Arrange
    mock_authorization_client.check.return_value = True

    # Act
    await getattr(plan_authorization, method_name)(user_id=USER_ID, **arguments)

    # Assert
    mock_authorization_client.check.assert_awaited_once_with(subject=USER, relation=expected_relation, object=PLATFORM)


@pytest.mark.asyncio
async def test_should_return_true_when_user_is_platform_admin(plan_authorization, mock_authorization_client):
    # Arrange
    mock_authorization_client.check.return_value = True

    # Act
    result = await plan_authorization.can_create_plan(user_id=USER_ID)

    # Assert
    assert result is True


@pytest.mark.asyncio
async def test_should_return_false_when_user_is_not_platform_admin(plan_authorization, mock_authorization_client):
    # Arrange
    mock_authorization_client.check.return_value = False

    # Act
    result = await plan_authorization.can_create_plan(user_id=USER_ID)

    # Assert
    assert result is False


@pytest.mark.asyncio
@pytest.mark.parametrize(
    "method_name, arguments",
    [
        ("can_create_plan", {}),
        ("can_read_plans", {}),
        ("can_read_plan", {"plan_id": PLAN_ID}),
        ("can_update_plan", {"plan_id": PLAN_ID}),
        ("can_delete_plan", {"plan_id": PLAN_ID}),
    ],
)
async def test_should_raise_when_openfga_fails(plan_authorization, mock_authorization_client, method_name, arguments):
    # Arrange
    mock_authorization_client.check.side_effect = RuntimeError("openfga down")

    # Act / Assert
    with pytest.raises(RuntimeError):
        await getattr(plan_authorization, method_name)(user_id=USER_ID, **arguments)
