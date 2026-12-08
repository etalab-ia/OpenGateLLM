from openfga_sdk.client.models import ClientTuple
import pytest
import pytest_asyncio

from api.infrastructure.openfga import OpenFgaAuthorizationClient


@pytest.fixture
def authorization_client(openfga_client) -> OpenFgaAuthorizationClient:
    return OpenFgaAuthorizationClient(client=openfga_client)


@pytest_asyncio.fixture
async def platform_admin_id(openfga_client) -> int:
    await openfga_client.write_tuples([ClientTuple(user="user:1", relation="admin", object="platform:api")])
    return 1
