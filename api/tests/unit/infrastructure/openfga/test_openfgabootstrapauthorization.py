from unittest.mock import create_autospec

from openfga_sdk.exceptions import ValidationException
import pytest

from api.domain.authorization import AuthorizationClient
from api.domain.authorization.entities import AuthorizationObject, PlatformRelation, RelationTuple
from api.infrastructure.openfga import OpenFgaBootstrapAuthorization

USER_ID = 1
USER = AuthorizationObject.user(USER_ID)
PLATFORM = AuthorizationObject.platform()
USER_IS_PLATFORM_ADMIN = RelationTuple(subject=USER, relation=PlatformRelation.ADMIN, object=PLATFORM)


@pytest.fixture
def mock_authorization_client():
    return create_autospec(AuthorizationClient, instance=True, spec_set=True)


@pytest.fixture
def bootstrap_authorization(mock_authorization_client) -> OpenFgaBootstrapAuthorization:
    return OpenFgaBootstrapAuthorization(openfga_client=mock_authorization_client)


@pytest.mark.asyncio
async def test_should_not_write_when_the_user_is_already_platform_admin(bootstrap_authorization, mock_authorization_client):
    # Arrange
    mock_authorization_client.check.return_value = True

    # Act
    await bootstrap_authorization.grant_platform_admin(user_id=USER_ID)

    # Assert
    mock_authorization_client.check.assert_awaited_once_with(subject=USER, relation=PlatformRelation.ADMIN, object=PLATFORM)
    mock_authorization_client.write_relation.assert_not_awaited()


@pytest.mark.asyncio
async def test_should_write_the_relation_when_the_user_is_not_platform_admin(bootstrap_authorization, mock_authorization_client):
    # Arrange
    mock_authorization_client.check.return_value = False

    # Act
    await bootstrap_authorization.grant_platform_admin(user_id=USER_ID)

    # Assert
    mock_authorization_client.write_relation.assert_awaited_once_with(USER_IS_PLATFORM_ADMIN)


@pytest.mark.asyncio
async def test_should_not_raise_when_the_write_fails_but_the_relation_holds(bootstrap_authorization, mock_authorization_client):
    # Arrange
    mock_authorization_client.check.side_effect = [False, True]
    mock_authorization_client.write_relation.side_effect = ValidationException()

    # Act / Assert: does not raise
    await bootstrap_authorization.grant_platform_admin(user_id=USER_ID)


@pytest.mark.asyncio
async def test_should_raise_when_the_write_fails_and_the_relation_does_not_hold(bootstrap_authorization, mock_authorization_client):
    # Arrange
    mock_authorization_client.check.side_effect = [False, False]
    mock_authorization_client.write_relation.side_effect = ValidationException()

    # Act / Assert
    with pytest.raises(ValidationException):
        await bootstrap_authorization.grant_platform_admin(user_id=USER_ID)
