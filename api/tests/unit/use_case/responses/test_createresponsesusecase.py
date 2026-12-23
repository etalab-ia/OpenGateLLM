from collections.abc import AsyncGenerator
from unittest.mock import create_autospec

import pytest

from api.domain.model.errors import TooBusyModelError
from api.domain.plan.entities import LimitType
from api.domain.provider.entities import ProviderChunkResponse, ProviderEndpoint, ProviderResponse
from api.domain.response.entities import CreateResponsesBody, Response, ResponsesStreamReader
from api.domain.router.entities import RouterType
from api.domain.router.errors import RouterRateLimitExceededError
from api.tests.integration.factories.vllm import VllmResponsesResponseFactory
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory
from api.use_cases.responses import (
    CreateResponsesCommand,
    CreateResponsesStreamUseCaseSuccess,
    CreateResponsesUseCase,
    CreateResponsesUseCaseSuccess,
)
from api.use_cases.services import ForwardedResponse, ForwardedStream, ProviderRequestForwarder, ProviderRequestStreamForwarder

MODEL_NAME = "responses-router"
HEADERS = {"x-ratelimit-remaining-requests": "9"}


@pytest.fixture
def use_case() -> CreateResponsesUseCase:
    return CreateResponsesUseCase(
        provider_request_forwarder=create_autospec(ProviderRequestForwarder, instance=True, spec_set=True),
        provider_request_stream_forwarder=create_autospec(ProviderRequestStreamForwarder, instance=True, spec_set=True),
    )


def _command(stream: bool) -> CreateResponsesCommand:
    return CreateResponsesCommand(
        payload=CreateResponsesBody(model=MODEL_NAME, input="hello", stream=stream),
        authenticated_user=AuthenticatedUserFactory(id=1, admin=True),
        authenticated_key=KeyFactory(),
    )


async def _chunk_stream(*contents: str) -> AsyncGenerator[ProviderChunkResponse]:
    for content in contents:
        yield ProviderChunkResponse(content=content, status_code=200)


class TestCreateResponsesUseCase:
    @pytest.mark.asyncio
    async def test_should_forward_the_request_to_the_responses_endpoint_when_it_does_not_ask_for_a_stream(self, use_case):
        # Arrange
        response = Response(**VllmResponsesResponseFactory())
        use_case.provider_request_forwarder.forward.return_value = ForwardedResponse(response=ProviderResponse(data=response), headers=HEADERS)
        command = _command(stream=False)

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result == CreateResponsesUseCaseSuccess(data=response, headers=HEADERS)
        use_case.provider_request_forwarder.forward.assert_awaited_once_with(
            command=command, router_type=RouterType.TEXT_GENERATION, endpoint=ProviderEndpoint.RESPONSES
        )
        use_case.provider_request_stream_forwarder.forward_stream.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_the_forwarding_error_when_the_full_response_fails(self, use_case):
        # Arrange
        error = TooBusyModelError(status_code=503, detail="provider busy")
        use_case.provider_request_forwarder.forward.return_value = error

        # Act
        result = await use_case.execute(command=_command(stream=False))

        # Assert
        assert result is error

    @pytest.mark.asyncio
    async def test_should_stream_with_the_responses_reader_and_no_sentinel_when_the_request_asks_for_a_stream(self, use_case):
        # Arrange
        chunks = _chunk_stream("event: response.completed")
        use_case.provider_request_stream_forwarder.forward_stream.return_value = ForwardedStream(chunks=chunks, headers=HEADERS)
        command = _command(stream=True)

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result == CreateResponsesStreamUseCaseSuccess(chunks=chunks, headers=HEADERS)
        use_case.provider_request_stream_forwarder.forward_stream.assert_awaited_once_with(
            command=command,
            router_type=RouterType.TEXT_GENERATION,
            endpoint=ProviderEndpoint.RESPONSES,
            stream_reader_type=ResponsesStreamReader,
        )
        use_case.provider_request_forwarder.forward.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_the_forwarding_error_when_the_stream_cannot_be_opened(self, use_case):
        # Arrange
        error = RouterRateLimitExceededError(id=1, limit_type=LimitType.RPM, headers={})
        use_case.provider_request_stream_forwarder.forward_stream.return_value = error

        # Act
        result = await use_case.execute(command=_command(stream=True))

        # Assert
        assert result is error
