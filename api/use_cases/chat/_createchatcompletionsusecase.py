from collections.abc import AsyncGenerator
from dataclasses import dataclass

from api.domain.chat.entities import ChatCompletion, ChatCompletionStreamReader, CreateChatCompletionsBody
from api.domain.provider.entities import ProviderChunkResponse, ProviderEndpoint
from api.domain.router.entities import RouterType
from api.use_cases.services import (
    ForwardedResponse,
    ForwardedStream,
    ProviderRequestForwarder,
    ProviderRequestForwardingError,
    ProviderRequestStreamForwarder,
    StreamForwardingCommand,
)


class CreateChatCompletionsCommand(StreamForwardingCommand[CreateChatCompletionsBody]): ...


@dataclass
class CreateChatCompletionsUseCaseSuccess:
    data: ChatCompletion
    headers: dict[str, str]


@dataclass
class CreateChatCompletionsStreamUseCaseSuccess:
    chunks: AsyncGenerator[ProviderChunkResponse]
    headers: dict[str, str]


type CreateChatCompletionsUseCaseResult = (
    CreateChatCompletionsUseCaseSuccess | CreateChatCompletionsStreamUseCaseSuccess | ProviderRequestForwardingError
)


class CreateChatCompletionsUseCase:
    ROUTER_TYPE = RouterType.TEXT_GENERATION
    ENDPOINT = ProviderEndpoint.CHAT_COMPLETIONS

    def __init__(
        self,
        provider_request_forwarder: ProviderRequestForwarder,
        provider_request_stream_forwarder: ProviderRequestStreamForwarder,
    ) -> None:
        self.provider_request_forwarder = provider_request_forwarder
        self.provider_request_stream_forwarder = provider_request_stream_forwarder

    async def execute(self, command: CreateChatCompletionsCommand) -> CreateChatCompletionsUseCaseResult:
        if not command.stream:
            result = await self.provider_request_forwarder.forward(command=command, router_type=self.ROUTER_TYPE, endpoint=self.ENDPOINT)
            match result:
                case ForwardedResponse() as forwarded_response:
                    return CreateChatCompletionsUseCaseSuccess(data=forwarded_response.response.data, headers=forwarded_response.headers)
                case error:
                    return error

        result = await self.provider_request_stream_forwarder.forward_stream(
            command=command,
            router_type=self.ROUTER_TYPE,
            endpoint=self.ENDPOINT,
            stream_reader_type=ChatCompletionStreamReader,
            stream_sentinel="data: [DONE]",
        )
        match result:
            case ForwardedStream() as forwarded_stream:
                return CreateChatCompletionsStreamUseCaseSuccess(chunks=forwarded_stream.chunks, headers=forwarded_stream.headers)
            case error:
                return error
