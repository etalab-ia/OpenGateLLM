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
HEADERS = {"x-ratelimit-remaining-requests": "9"}


@pytest.fixture
def use_case() -> CreateResponsesUseCase:
    return CreateResponsesUseCase(
        provider_request_forwarder=create_autospec(ProviderRequestForwarder, instance=True, spec_set=True),
    )


def _command():
    return CreateResponsesCommand(
        payload=CreateResponsesBody(model=MODEL_NAME, input="hello"),
        authenticated_user=AuthenticatedUserFactory(id=1, admin=True),
        authenticated_key=KeyFactory(),
    )


class TestCreateResponsesUseCase:
    @pytest.mark.asyncio
    async def test_should_forward_the_request_to_the_responses_endpoint_when_it_does_not_ask_for_a_stream(self, use_case):
        # Arrange
        response = Response(**VllmResponsesResponseFactory())
        use_case.provider_request_forwarder.forward.return_value = ForwardedResponse(response=ProviderResponse(data=response), headers=HEADERS)
        command = _command()

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result == CreateResponsesUseCaseSuccess(data=response, headers=HEADERS)
        use_case.provider_request_forwarder.forward.assert_awaited_once_with(
            command=command, router_type=RouterType.TEXT_GENERATION, endpoint=ProviderEndpoint.RESPONSES
        )
        use_case.provider_request_forwarder.forward_stream.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_the_forwarding_error_when_the_full_response_fails(self, use_case):
        # Arrange
        error = TooBusyModelError(status_code=503, detail="provider busy")
        use_case.provider_request_forwarder.forward.return_value = error

        # Act
        result = await use_case.execute(command=_command())

        # Assert
        assert result is error
