from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass
from datetime import datetime

from api.domain.chat.entities import ChatCompletion, ChatCompletionStreamReader, CreateChatCompletionsBody
from api.domain.model.errors import StatusCodeModelError
from api.domain.provider import ProviderClient
from api.domain.provider.entities import ProviderChunkResponse, ProviderEndpoint, ProviderRequest
from api.domain.router import ProviderReservation
from api.domain.router.entities import Router, RouterType
from api.domain.usage import UsageContext
from api.domain.user.views import AuthenticatedUserView
from api.use_cases._providerrequestforwardingusecase import ProviderRequestForwardingUseCase
from api.use_cases.services import (
    AdmittedRequest,
    ForwardedResponse,
    ForwardingCommand,
    ProviderRequestForwarder,
    ProviderRequestForwardingUseCaseError,
    ProviderReserver,
    RequestAdmitter,
    UsageBiller,
)


class CreateChatCompletionsCommand(ForwardingCommand[CreateChatCompletionsBody]):
    @property
    def stream(self) -> bool:
        return self.payload.stream


@dataclass
class CreateChatCompletionsUseCaseSuccess:
    data: ChatCompletion
    headers: dict[str, str]


@dataclass
class CreateChatCompletionsStreamUseCaseSuccess:
    chunks: AsyncGenerator[ProviderChunkResponse]
    headers: dict[str, str]


type CreateChatCompletionsUseCaseResult = (
    CreateChatCompletionsUseCaseSuccess | CreateChatCompletionsStreamUseCaseSuccess | ProviderRequestForwardingUseCaseError
)


class CreateChatCompletionsUseCase(ProviderRequestForwardingUseCase[CreateChatCompletionsCommand, CreateChatCompletionsUseCaseResult]):
    ROUTER_TYPE = RouterType.TEXT_GENERATION
    ENDPOINT = ProviderEndpoint.CHAT_COMPLETIONS

    def __init__(
        self,
        provider_client: ProviderClient,
        provider_request_forwarder: ProviderRequestForwarder,
        provider_reserver: ProviderReserver,
        request_admitter: RequestAdmitter,
        usage_biller: UsageBiller,
        usage_context: UsageContext,
    ) -> None:
        super().__init__(provider_request_forwarder=provider_request_forwarder)
        self.provider_client = provider_client
        self.provider_reserver = provider_reserver
        self.request_admitter = request_admitter
        self.usage_biller = usage_biller
        self.usage_context = usage_context

    async def execute(self, command: CreateChatCompletionsCommand) -> CreateChatCompletionsUseCaseResult:
        if not command.stream:
            result = await self.provider_request_forwarder.forward(command=command, router_type=self.ROUTER_TYPE, endpoint=self.ENDPOINT)
            match result:
                case ForwardedResponse() as forwarded_response:
                    return CreateChatCompletionsUseCaseSuccess(data=forwarded_response.response.data, headers=forwarded_response.headers)
                case error:
                    return error

        result = await self.request_admitter.admit(command=command, router_type=self.ROUTER_TYPE)
        match result:
            case AdmittedRequest() as admitted_request:
                pass
            case error:
                return error

        authenticated_user = command.authenticated_user
        router = admitted_request.router
        request_id = self.usage_context.get_request_id()
        request = ProviderRequest(id=request_id, endpoint=self.ENDPOINT, payload=command.payload)

        result = await self.provider_reserver.reserve(router=router, request_id=request_id, priority=authenticated_user.priority)
        match result:
            case ProviderReservation() as reservation:
                provider = reservation.provider
            case error:
                return error

        self.usage_context.record_provider(provider_id=provider.id, provider_model_name=provider.model_name)
        try:
            result = await self.provider_client.forward_stream(provider=provider, request=request)
        except BaseException:
            await self.provider_reserver.release(reservation=reservation)
            raise

        match result:
            case AsyncGenerator() as provider_chunks:
                pass
            case error:
                await self.provider_reserver.release(reservation=reservation)
                return error

        # from here on the stream owns the reservation and releases it once consumed or closed
        return CreateChatCompletionsStreamUseCaseSuccess(
            chunks=self._forward_stream_to_client(
                authenticated_user=authenticated_user,
                router=router,
                reservation=reservation,
                provider_chunks=provider_chunks,
                estimated_prompt_tokens=admitted_request.estimated_prompt_tokens,
                request_id=request_id,
            ),
            headers=admitted_request.build_limit_headers(),
        )

    async def _forward_stream_to_client(
        self,
        authenticated_user: AuthenticatedUserView,
        router: Router,
        reservation: ProviderReservation,
        provider_chunks: AsyncGenerator[ProviderChunkResponse],
        estimated_prompt_tokens: int,
        request_id: str,
    ) -> AsyncGenerator[ProviderChunkResponse]:
        provider = reservation.provider
        stream_reader = ChatCompletionStreamReader(model=router.name, request_id=request_id)
        stream_was_fully_read = False

        try:
            async with aclosing(provider_chunks):
                try:
                    async for chunk in provider_chunks:
                        if chunk.status_code // 100 != 2:
                            # a stream that already answered 200 fails without any exception the middleware could see
                            self.usage_context.record_error(error=StatusCodeModelError.__name__)
                            yield chunk
                            return

                        line = stream_reader.read(chunk.content)
                        if stream_reader.has_reached_stream_end:
                            break
                        if line is not None:
                            yield ProviderChunkResponse(content=line, status_code=chunk.status_code)

                    stream_was_fully_read = True
                finally:
                    stream_was_cut_after_delivery = not stream_was_fully_read and stream_reader.has_delivered_chunks
                    if stream_was_cut_after_delivery:
                        self.usage_biller.bill(
                            authenticated_user=authenticated_user,
                            router=router,
                            provider=provider,
                            estimated_prompt_tokens=estimated_prompt_tokens,
                            completions=stream_reader.delivered_completions,
                            provider_usage=None,
                            latency=self.usage_context.elapsed_ms(),
                            ttft=self._measure_ttft(first_token_at=stream_reader.first_token_at),
                        )

                if stream_was_fully_read:
                    usage = self.usage_biller.bill(
                        authenticated_user=authenticated_user,
                        router=router,
                        provider=provider,
                        estimated_prompt_tokens=estimated_prompt_tokens,
                        completions=stream_reader.delivered_completions,
                        provider_usage=stream_reader.provider_usage,
                        latency=self.usage_context.elapsed_ms(),
                        ttft=self._measure_ttft(first_token_at=stream_reader.first_token_at),
                    )
                    yield ProviderChunkResponse(content=stream_reader.build_usage_line(usage=usage), status_code=200)
                    yield ProviderChunkResponse(content="data: [DONE]", status_code=200)
        finally:
            await self.provider_reserver.release(reservation=reservation)

    def _measure_ttft(self, first_token_at: datetime | None) -> int | None:
        return self.usage_context.elapsed_ms(at=first_token_at) if first_token_at is not None else None
