from collections.abc import AsyncGenerator
from contextlib import aclosing
from dataclasses import dataclass
from datetime import datetime
from typing import Protocol

from api.domain.model.errors import StatusCodeModelError, TooBusyModelError, UnknownModelError
from api.domain.provider import ProviderClient
from api.domain.provider.entities import ProviderChunkResponse, ProviderEndpoint, ProviderRequest, ProviderResponse
from api.domain.provider.errors import (
    NoAvailableProviderError,
    ProviderAdapterValidationRequestError,
    ProviderAdapterValidationResponseError,
    UnsupportedProviderEndpointError,
)
from api.domain.router import ProviderReservation
from api.domain.router.entities import Router, RouterType
from api.domain.usage import UsageContext
from api.domain.usage.entities import Usage
from api.domain.user.views import AuthenticatedUserView

from ._forwardingcommand import ForwardingCommand
from ._providerreserver import ProviderReserver
from ._requestadmitter import AdmittedRequest, RequestAdmissionError, RequestAdmitter
from ._usagebiller import UsageBiller

type ProviderCallError = (
    NoAvailableProviderError
    | ProviderAdapterValidationRequestError
    | ProviderAdapterValidationResponseError
    | TooBusyModelError
    | StatusCodeModelError
    | UnknownModelError
    | UnsupportedProviderEndpointError
)
type ProviderRequestForwardingError = RequestAdmissionError | ProviderCallError


@dataclass
class ForwardedResponse:
    response: ProviderResponse
    headers: dict[str, str]


@dataclass
class ForwardedStream:
    chunks: AsyncGenerator[ProviderChunkResponse]
    headers: dict[str, str]


class ProviderStreamReader(Protocol):
    """What the forwarder needs from the reader of one endpoint's stream: the domain keeps the wire format."""

    provider_usage: Usage | None
    provider_error: str | None
    """An error the provider reported inside a well-formed stream; relayed to the client, recorded on the trace."""
    first_token_at: datetime | None
    has_reached_stream_end: bool

    def __init__(self, model: str, request_id: str) -> None: ...

    @property
    def has_delivered_chunks(self) -> bool: ...

    @property
    def delivered_completions(self) -> list[str]: ...

    def read(self, line: str) -> str | None: ...

    def build_error_content(self, content: str) -> str:
        """The data of the event announcing that the provider failed after the stream started."""
        ...

    def build_usage_line(self, usage: Usage) -> str: ...


@dataclass
class ReservedRequest:
    admitted_request: AdmittedRequest
    reservation: ProviderReservation
    request: ProviderRequest


class ProviderRequestForwarder:
    def __init__(
        self,
        provider_client: ProviderClient,
        provider_reserver: ProviderReserver,
        request_admitter: RequestAdmitter,
        usage_biller: UsageBiller,
        usage_context: UsageContext,
    ) -> None:
        self.provider_client = provider_client
        self.provider_reserver = provider_reserver
        self.request_admitter = request_admitter
        self.usage_biller = usage_biller
        self.usage_context = usage_context

    async def forward(
        self, command: ForwardingCommand, router_type: RouterType, endpoint: ProviderEndpoint
    ) -> ForwardedResponse | ProviderRequestForwardingError:
        result = await self._admit_and_reserve(command=command, router_type=router_type, endpoint=endpoint)
        match result:
            case ReservedRequest() as reserved_request:
                pass
            case error:
                return error

        admitted_request = reserved_request.admitted_request
        provider = reserved_request.reservation.provider
        try:
            result = await self.provider_client.forward(provider=provider, request=reserved_request.request)
            latency = self.usage_context.elapsed_ms()
        finally:
            await self.provider_reserver.release(reservation=reserved_request.reservation)

        match result:
            case ProviderResponse() as provider_response:
                if (provider_error := provider_response.get_error()) is not None:
                    self.usage_context.record_error(error=provider_error)
                    return ForwardedResponse(
                        response=provider_response.with_usage(Usage()), headers=admitted_request.build_limit_headers(charged=False)
                    )

                usage = self.usage_biller.bill(
                    authenticated_user=command.authenticated_user,
                    router=admitted_request.router,
                    provider=provider,
                    estimated_prompt_tokens=admitted_request.estimated_prompt_tokens,
                    completions=provider_response.get_completions(),
                    provider_usage=provider_response.get_usage(),
                    latency=latency,
                )
                return ForwardedResponse(response=provider_response.with_usage(usage), headers=admitted_request.build_limit_headers())
            case error:
                return error

    async def _admit_and_reserve(
        self, command: ForwardingCommand, router_type: RouterType, endpoint: ProviderEndpoint
    ) -> ReservedRequest | RequestAdmissionError | NoAvailableProviderError:
        result = await self.request_admitter.admit(command=command, router_type=router_type)
        match result:
            case AdmittedRequest() as admitted_request:
                pass
            case error:
                return error

        request_id = self.usage_context.get_request_id()
        result = await self.provider_reserver.reserve(
            router=admitted_request.router, request_id=request_id, priority=command.authenticated_user.priority
        )
        match result:
            case ProviderReservation() as reservation:
                pass
            case error:
                return error

        provider = reservation.provider
        self.usage_context.record_provider(provider_id=provider.id, provider_model_name=provider.model_name)

        return ReservedRequest(
            admitted_request=admitted_request,
            reservation=reservation,
            request=ProviderRequest(id=request_id, endpoint=endpoint, payload=command.payload),
        )

    async def forward_stream(
        self,
        command: ForwardingCommand,
        router_type: RouterType,
        endpoint: ProviderEndpoint,
        stream_reader_type: type[ProviderStreamReader],
        stream_sentinel: str | None = None,
    ) -> ForwardedStream | ProviderRequestForwardingError:
        """Forward a streamed request; `stream_sentinel` is the line closing the stream when the endpoint has one."""
        result = await self._admit_and_reserve(command=command, router_type=router_type, endpoint=endpoint)
        match result:
            case ReservedRequest() as reserved_request:
                pass
            case error:
                return error

        admitted_request = reserved_request.admitted_request
        reservation = reserved_request.reservation
        try:
            result = await self.provider_client.forward_stream(provider=reservation.provider, request=reserved_request.request)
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
        router = admitted_request.router
        return ForwardedStream(
            chunks=self._forward_stream_to_client(
                authenticated_user=command.authenticated_user,
                router=router,
                reservation=reservation,
                provider_chunks=provider_chunks,
                estimated_prompt_tokens=admitted_request.estimated_prompt_tokens,
                stream_reader=stream_reader_type(model=router.name, request_id=reserved_request.request.id),
                stream_sentinel=stream_sentinel,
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
        stream_reader: ProviderStreamReader,
        stream_sentinel: str | None,
    ) -> AsyncGenerator[ProviderChunkResponse]:
        provider = reservation.provider
        stream_was_fully_read = False
        stream_has_started = False

        try:
            async with aclosing(provider_chunks):
                try:
                    async for chunk in provider_chunks:
                        if chunk.status_code // 100 != 2:
                            # a stream that already answered 200 fails without any exception the middleware could see
                            self.usage_context.record_error(error=StatusCodeModelError.__name__)
                            # before the first line, the error is the body of the response, with its status: it stays as is
                            if stream_has_started:
                                chunk = chunk.model_copy(update={"content": stream_reader.build_error_content(content=chunk.content)})
                            yield chunk
                            return

                        line = stream_reader.read(chunk.content)
                        if stream_reader.has_reached_stream_end:
                            break
                        if line is not None:
                            stream_has_started = True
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
                    if stream_reader.provider_error is not None:
                        self.usage_context.record_error(error=stream_reader.provider_error)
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
                    if stream_sentinel is not None:
                        yield ProviderChunkResponse(content=stream_sentinel, status_code=200)
        finally:
            await self.provider_reserver.release(reservation=reservation)

    def _measure_ttft(self, first_token_at: datetime | None) -> int | None:
        return self.usage_context.elapsed_ms(at=first_token_at) if first_token_at is not None else None
