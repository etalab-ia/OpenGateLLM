from openfga_sdk.models import ReadRequestTupleKey
import pytest

from api.infrastructure.openfga._openfgaprojectauthorization import OpenFgaProjectAuthorization

PROJECT_ID = 1
ORGANIZATION_ID = 2


@pytest.fixture
def project_authorization(authorization_client) -> OpenFgaProjectAuthorization:
    return OpenFgaProjectAuthorization(openfga_client=authorization_client)


@pytest.mark.asyncio(loop_scope="session")
async def test_should_link_the_project_to_its_organization_when_registering_the_project(project_authorization, openfga_client):
    # Act
    await project_authorization.register_project(project_id=PROJECT_ID, organization_id=ORGANIZATION_ID)

    # Assert
    response = await openfga_client.read(ReadRequestTupleKey(object=f"project:{PROJECT_ID}"))
    assert [(stored.key.user, stored.key.relation, stored.key.object) for stored in response.tuples] == [
        (f"organization:{ORGANIZATION_ID}", "organization", f"project:{PROJECT_ID}")
    ]
