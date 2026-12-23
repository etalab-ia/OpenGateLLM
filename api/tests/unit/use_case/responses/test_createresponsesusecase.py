from unittest.mock import create_autospec

import pytest

from api.domain.model.errors import TooBusyModelError
from api.domain.provider.entities import ProviderEndpoint, ProviderResponse
from api.domain.response.entities import CreateResponsesBody, Response
from api.domain.router.entities import RouterType
from api.tests.integration.factories.vllm import VllmResponsesResponseFactory
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory
from api.use_cases.responses import CreateResponsesCommand, CreateResponsesUseCase, CreateResponsesUseCaseSuccess
from api.use_cases.services import ForwardedResponse, ProviderRequestForwarder

MODEL_NAME = "responses-router"
HEADERS = {"x-ratelimit-remaining-requests": "99"}


@pytest.fixture
def sample_data():
    return Response(**VllmResponsesResponseFactory())


@pytest.fixture
def mock_provider_request_forwarder(sample_data):
    provider_request_forwarder = create_autospec(ProviderRequestForwarder, instance=True, spec_set=True)
    provider_request_forwarder.forward.return_value = ForwardedResponse(response=ProviderResponse(data=sample_data), headers=HEADERS)
    return provider_request_forwarder


@pytest.fixture
def use_case(mock_provider_request_forwarder) -> CreateResponsesUseCase:
    return CreateResponsesUseCase(provider_request_forwarder=mock_provider_request_forwarder)


@pytest.fixture
def command():
    return CreateResponsesCommand(
        payload=CreateResponsesBody(model=MODEL_NAME, input="hello"),
        authenticated_user=AuthenticatedUserFactory(id=1, admin=True),
        authenticated_key=KeyFactory(),
    )


class TestCreateResponsesUseCase:
    @pytest.mark.asyncio
    async def test_should_return_the_data_with_the_rate_limit_headers_when_the_provider_answers(
        self, use_case, command, sample_data, mock_provider_request_forwarder
    ):
        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result == CreateResponsesUseCaseSuccess(data=sample_data, headers=HEADERS)
        mock_provider_request_forwarder.forward.assert_awaited_once_with(
            command=command, router_type=RouterType.TEXT_GENERATION, endpoint=ProviderEndpoint.RESPONSES
        )

    @pytest.mark.asyncio
    async def test_should_return_the_forwarding_error_when_the_request_fails(self, use_case, command, mock_provider_request_forwarder):
        # Arrange
        error = TooBusyModelError(status_code=503, detail="busy")
        mock_provider_request_forwarder.forward.return_value = error

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result is error
