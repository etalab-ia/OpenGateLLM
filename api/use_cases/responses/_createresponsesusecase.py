from collections.abc import AsyncGenerator
from dataclasses import dataclass

from api.domain.provider.entities import ProviderChunkResponse, ProviderEndpoint
from api.domain.response.entities import CreateResponsesBody, Response, ResponsesStreamReader
from api.domain.router.entities import RouterType
from api.use_cases.services import (
    ForwardedResponse,
    ForwardedStream,
    ProviderRequestForwarder,
    ProviderRequestForwardingError,
    ProviderRequestStreamForwarder,
    StreamForwardingCommand,
)


class CreateResponsesCommand(StreamForwardingCommand[CreateResponsesBody]): ...


@dataclass
class CreateResponsesUseCaseSuccess:
    data: Response
    headers: dict[str, str]


@dataclass
class CreateResponsesStreamUseCaseSuccess:
    chunks: AsyncGenerator[ProviderChunkResponse]
    headers: dict[str, str]


type CreateResponsesUseCaseResult = CreateResponsesUseCaseSuccess | CreateResponsesStreamUseCaseSuccess | ProviderRequestForwardingError


class CreateResponsesUseCase:
    ROUTER_TYPE = RouterType.TEXT_GENERATION
    ENDPOINT = ProviderEndpoint.RESPONSES

    def __init__(
        self,
        provider_request_forwarder: ProviderRequestForwarder,
        provider_request_stream_forwarder: ProviderRequestStreamForwarder,
    ) -> None:
        self.provider_request_forwarder = provider_request_forwarder
        self.provider_request_stream_forwarder = provider_request_stream_forwarder

    async def execute(self, command: CreateResponsesCommand) -> CreateResponsesUseCaseResult:
        if not command.stream:
            result = await self.provider_request_forwarder.forward(command=command, router_type=self.ROUTER_TYPE, endpoint=self.ENDPOINT)
            match result:
                case ForwardedResponse() as forwarded_response:
                    return CreateResponsesUseCaseSuccess(data=forwarded_response.response.data, headers=forwarded_response.headers)
                case error:
                    return error

        result = await self.provider_request_stream_forwarder.forward_stream(
            command=command,
            router_type=self.ROUTER_TYPE,
            endpoint=self.ENDPOINT,
            stream_reader_type=ResponsesStreamReader,
        )
        match result:
            case ForwardedStream() as forwarded_stream:
                return CreateResponsesStreamUseCaseSuccess(chunks=forwarded_stream.chunks, headers=forwarded_stream.headers)
            case error:
                return error
