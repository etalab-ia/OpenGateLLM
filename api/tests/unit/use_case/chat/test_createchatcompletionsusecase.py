from collections.abc import AsyncGenerator
from unittest.mock import create_autospec

import pytest

from api.domain.chat.entities import ChatCompletion, ChatCompletionStreamReader, CreateChatCompletionsBody
from api.domain.model.errors import TooBusyModelError
from api.domain.plan.entities import LimitType
from api.domain.provider.entities import ProviderChunkResponse, ProviderEndpoint, ProviderResponse
from api.domain.router.entities import RouterType
from api.domain.router.errors import RouterRateLimitExceededError
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory
from api.use_cases.chat import (
    CreateChatCompletionsCommand,
    CreateChatCompletionsStreamUseCaseSuccess,
    CreateChatCompletionsUseCase,
    CreateChatCompletionsUseCaseSuccess,
)
from api.use_cases.services import ForwardedResponse, ForwardedStream, ProviderRequestForwarder, ProviderRequestStreamForwarder

MODEL_NAME = "chat-router"
HEADERS = {"x-ratelimit-remaining-requests": "9"}


@pytest.fixture
def use_case() -> CreateChatCompletionsUseCase:
    return CreateChatCompletionsUseCase(
        provider_request_forwarder=create_autospec(ProviderRequestForwarder, instance=True, spec_set=True),
        provider_request_stream_forwarder=create_autospec(ProviderRequestStreamForwarder, instance=True, spec_set=True),
    )


def _command(stream: bool) -> CreateChatCompletionsCommand:
    return CreateChatCompletionsCommand(
        payload=CreateChatCompletionsBody(model=MODEL_NAME, messages=[{"role": "user", "content": "hello"}], stream=stream),
        authenticated_user=AuthenticatedUserFactory(id=1, admin=True),
        authenticated_key=KeyFactory(),
    )


async def _chunk_stream(*contents: str) -> AsyncGenerator[ProviderChunkResponse]:
    for content in contents:
        yield ProviderChunkResponse(content=content, status_code=200)


class TestCreateChatCompletionsUseCase:
    @pytest.mark.asyncio
    async def test_should_forward_the_request_to_the_chat_completions_endpoint_when_it_does_not_ask_for_a_stream(self, use_case):
        # Arrange
        completion = ChatCompletion(
            id="chat-1",
            model=MODEL_NAME,
            object="chat.completion",
            created=0,
            choices=[{"index": 0, "finish_reason": "stop", "message": {"role": "assistant", "content": "hi there"}}],
        )
        use_case.provider_request_forwarder.forward.return_value = ForwardedResponse(response=ProviderResponse(data=completion), headers=HEADERS)
        command = _command(stream=False)

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result == CreateChatCompletionsUseCaseSuccess(data=completion, headers=HEADERS)
        use_case.provider_request_forwarder.forward.assert_awaited_once_with(
            command=command, router_type=RouterType.TEXT_GENERATION, endpoint=ProviderEndpoint.CHAT_COMPLETIONS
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
    async def test_should_stream_with_the_chat_reader_and_the_done_sentinel_when_the_request_asks_for_a_stream(self, use_case):
        # Arrange
        chunks = _chunk_stream("data: [DONE]")
        use_case.provider_request_stream_forwarder.forward_stream.return_value = ForwardedStream(chunks=chunks, headers=HEADERS)
        command = _command(stream=True)

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result == CreateChatCompletionsStreamUseCaseSuccess(chunks=chunks, headers=HEADERS)
        use_case.provider_request_stream_forwarder.forward_stream.assert_awaited_once_with(
            command=command,
            router_type=RouterType.TEXT_GENERATION,
            endpoint=ProviderEndpoint.CHAT_COMPLETIONS,
            stream_reader_type=ChatCompletionStreamReader,
            stream_sentinel="data: [DONE]",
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
