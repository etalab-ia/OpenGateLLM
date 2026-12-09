from collections.abc import Callable
from uuid import uuid4

from openfga_sdk import WriteAuthorizationModelRequest
import pytest

from api.infrastructure.configuration import Configuration, Dependencies
from api.infrastructure.configuration.sections import OpenFgaDependency
from api.lifespan import create_openfga_client
from api.tests.integration.openfgafixtures import TEST_OPENFGA_API_TOKEN, TEST_OPENFGA_URL


@pytest.fixture
def configuration_for(test_configuration) -> Callable[[str], Configuration]:
    def configuration_for(store_name: str) -> Configuration:
        openfga = OpenFgaDependency(url=TEST_OPENFGA_URL, api_token=TEST_OPENFGA_API_TOKEN, store_name=store_name)
        return test_configuration.model_copy(update={"dependencies": Dependencies.model_construct(openfga=openfga)})

    return configuration_for


@pytest.mark.asyncio(loop_scope="session")
async def test_should_use_the_store_and_its_latest_model_when_the_store_exists(openfga_client, openfga_model, configuration_for):
    # Arrange
    store = await openfga_client.get_store()
    latest_model = await openfga_client.write_authorization_model(WriteAuthorizationModelRequest(**openfga_model))

    # Act
    client = await create_openfga_client(configuration_for(store.name))
    await client.close()

    # Assert
    assert client.get_store_id() == store.id
    assert client.get_authorization_model_id() == latest_model.authorization_model_id


@pytest.mark.asyncio(loop_scope="session")
async def test_should_raise_when_no_store_has_the_name(configuration_for):
    # Act / Assert
    with pytest.raises(RuntimeError, match="found 0"):
        await create_openfga_client(configuration_for(f"missing-{uuid4().hex}"))
