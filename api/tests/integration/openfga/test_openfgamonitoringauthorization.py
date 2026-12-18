from openfga_sdk.client.models import ClientTuple
import pytest

from api.infrastructure.openfga import OpenFgaMonitoringAuthorization

USER_ID = 2


@pytest.fixture
def monitoring_authorization(authorization_client) -> OpenFgaMonitoringAuthorization:
    return OpenFgaMonitoringAuthorization(openfga_client=authorization_client)


@pytest.mark.asyncio(loop_scope="session")
async def test_should_allow_reading_metrics_when_the_user_is_platform_admin(monitoring_authorization, platform_admin_id):
    # Act
    allowed = await monitoring_authorization.can_read_metrics(user_id=platform_admin_id)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
async def test_should_allow_reading_metrics_when_the_user_holds_can_read_metrics(monitoring_authorization, openfga_client):
    # Arrange
    await openfga_client.write_tuples([ClientTuple(user=f"user:{USER_ID}", relation="can_read_metrics", object="platform:api")])

    # Act
    allowed = await monitoring_authorization.can_read_metrics(user_id=USER_ID)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.usefixtures("platform_admin_id")
async def test_should_deny_reading_metrics_when_the_user_holds_no_platform_tuple(monitoring_authorization):
    # Act
    allowed = await monitoring_authorization.can_read_metrics(user_id=USER_ID)

    # Assert
    assert allowed is False
