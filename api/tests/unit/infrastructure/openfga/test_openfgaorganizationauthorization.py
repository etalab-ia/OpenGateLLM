from unittest.mock import create_autospec

import pytest

from api.domain.authorization import AuthorizationClient
from api.domain.authorization.entities import AuthorizationObject, OrganizationRelation, PlatformRelation
from api.infrastructure.openfga._openfgaorganizationauthorization import OpenFgaOrganizationAuthorization

USER_ID = 1
ORGANIZATION_ID = 2
USER = AuthorizationObject.user(USER_ID)
PLATFORM = AuthorizationObject.platform()
ORGANIZATION = AuthorizationObject.organization(ORGANIZATION_ID)
CHECKS = [
    pytest.param(
        lambda authorization: authorization.can_read_organization(user_id=USER_ID),
        PlatformRelation.CAN_READ_ORGANIZATION,
        PLATFORM,
        id="can_read_organization",
    ),
    pytest.param(
        lambda authorization: authorization.can_read_my_organization(user_id=USER_ID, organization_id=ORGANIZATION_ID),
        OrganizationRelation.CAN_READ,
        ORGANIZATION,
        id="can_read_my_organization",
    ),
    pytest.param(
        lambda authorization: authorization.can_create_organization(user_id=USER_ID),
        PlatformRelation.CAN_CREATE_ORGANIZATION,
        PLATFORM,
        id="can_create_organization",
    ),
    pytest.param(
        lambda authorization: authorization.can_delete_organization(user_id=USER_ID, organization_id=ORGANIZATION_ID),
        OrganizationRelation.CAN_DELETE,
        ORGANIZATION,
        id="can_delete_organization",
    ),
    pytest.param(
        lambda authorization: authorization.can_update_organization(user_id=USER_ID, organization_id=ORGANIZATION_ID),
        OrganizationRelation.CAN_UPDATE,
        ORGANIZATION,
        id="can_update_organization",
    ),
]


@pytest.fixture
def mock_authorization_client():
    return create_autospec(AuthorizationClient, instance=True, spec_set=True)


@pytest.fixture
def organization_authorization(mock_authorization_client) -> OpenFgaOrganizationAuthorization:
    return OpenFgaOrganizationAuthorization(openfga_client=mock_authorization_client)


@pytest.mark.asyncio
@pytest.mark.parametrize(("check", "expected_relation", "expected_object"), CHECKS)
async def test_should_check_the_expected_relation_when_called(
    organization_authorization, mock_authorization_client, check, expected_relation, expected_object
):
    # Act
    await check(organization_authorization)

    # Assert
    mock_authorization_client.check.assert_awaited_once_with(subject=USER, relation=expected_relation, object=expected_object)
