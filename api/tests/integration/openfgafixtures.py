import json
import os
import subprocess
from uuid import uuid4

from openfga_sdk import ClientConfiguration, CreateStoreRequest, WriteAuthorizationModelRequest
from openfga_sdk.client import OpenFgaClient
from openfga_sdk.credentials import CredentialConfiguration, Credentials
import pytest
import pytest_asyncio

TEST_OPENFGA_URL = os.getenv("TEST_OPENFGA_URL", "http://localhost:8080")
TEST_OPENFGA_API_TOKEN = os.getenv("TEST_OPENFGA_API_TOKEN", "changeme")


@pytest.fixture(scope="session")
def openfga_model() -> dict:
    command = ["fga", "model", "transform", "--file", "api/infrastructure/openfga/model.fga", "--output-format", "json"]
    return json.loads(subprocess.run(command, check=True, capture_output=True, text=True).stdout)


@pytest_asyncio.fixture(scope="session")
async def test_openfga_client():
    credentials = Credentials(method="api_token", configuration=CredentialConfiguration(api_token=TEST_OPENFGA_API_TOKEN))
    client = OpenFgaClient(ClientConfiguration(api_url=TEST_OPENFGA_URL, credentials=credentials))

    yield client

    await client.close()


@pytest_asyncio.fixture(scope="function")
async def openfga_client(test_openfga_client, openfga_model):
    """A fresh store per test: OpenFGA has no rollback, so the test starts and ends with no relation."""
    store = await test_openfga_client.create_store(CreateStoreRequest(name=f"test-{uuid4().hex}"))
    test_openfga_client.set_store_id(store.id)
    model = await test_openfga_client.write_authorization_model(WriteAuthorizationModelRequest(**openfga_model))
    test_openfga_client.set_authorization_model_id(model.authorization_model_id)

    yield test_openfga_client

    await test_openfga_client.delete_store()
