from collections.abc import AsyncGenerator
from datetime import UTC, datetime
from unittest.mock import create_autospec

import pytest

from api.domain import ForwardablePayload
from api.domain.model.errors import TooBusyModelError
from api.domain.provider import ProviderClient
from api.domain.provider.entities import ProviderChunkResponse, ProviderEndpoint, ProviderJsonResponse, ProviderResponse, ProviderType
from api.domain.provider.errors import NoAvailableProviderError, ProviderAdapterValidationRequestError
from api.domain.router import ProviderReservation
from api.domain.router.entities import RouterRateLimitState, RouterType, RpmRateLimitState
from api.domain.router.errors import RouterNotFoundError
from api.domain.usage import UsageContext
from api.domain.usage.entities import EnvironmentalImpacts, Usage
from api.domain.user.entities import UserPriority
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory, ProviderFactory, RouterFactory
from api.use_cases.services import (
    AdmittedRequest,
    ForwardedResponse,
    ForwardedStream,
    ForwardingCommand,
    ProviderRequestForwarder,
    ProviderReserver,
    RequestAdmitter,
    UsageBiller,
)

ROUTER_NAME = "test-router"
ROUTER_TYPE = RouterType.TEXT_GENERATION
ENDPOINT = ProviderEndpoint.CHAT_COMPLETIONS
REQUEST_ID = "req-123"
FIRST_TOKEN_AT = datetime(2026, 9, 18, 15, 0, tzinfo=UTC)
LATENCY_MS = 1200
TTFT_MS = 300
SENTINEL = "end-of-stream"
BILLED_USAGE = Usage(prompt_tokens=30, completion_tokens=10, total_tokens=40, impacts=EnvironmentalImpacts(kWh=1.0, kgCO2eq=2.0))


class ForwardingTestPayload(ForwardablePayload):
    model: str | None = ROUTER_NAME

    def get_prompts(self) -> list[str]:
        return ["hello"]


class ForwardingTestData(ProviderJsonResponse):
    id: str = "req-1"
    usage: Usage | None = None
    error: str | None = None

    def get_error(self) -> str | None:
        return self.error

    def get_completions(self) -> list[str]:
        return ["world"]


class ForwardingTestCommand(ForwardingCommand[ForwardingTestPayload]): ...


class StreamTestReader:
    """A wire format reduced to what the forwarder reads from a reader, so that each line says what it stands for.

    `text:<t>` is a delivered completion, `usage:<prompt>,<completion>` the provider's usage, `failed:<e>` an error the
    provider reports before ending the stream, `end` the end of the stream; anything else is relayed untouched and
    delivers nothing.
    """

    def __init__(self, model: str, request_id: str) -> None:
        self.model = model
        self.request_id = request_id
        self.delivered_completions: list[str] = []
        self.provider_usage: Usage | None = None
        self.provider_error: str | None = None
        self.first_token_at: datetime | None = None
        self.has_reached_stream_end = False

    @property
    def has_delivered_chunks(self) -> bool:
        return bool(self.delivered_completions)

    def read(self, line: str) -> str | None:
        if line == "end":
            self.has_reached_stream_end = True
            return None
        if line.startswith("failed:"):
            self.provider_error = line.removeprefix("failed:")
            self.has_reached_stream_end = True
            return None
        if line.startswith("usage:"):
            prompt_tokens, completion_tokens = (int(tokens) for tokens in line.removeprefix("usage:").split(","))
            self.provider_usage = Usage(
                prompt_tokens=prompt_tokens, completion_tokens=completion_tokens, total_tokens=prompt_tokens + completion_tokens
            )
            return None
        if line.startswith("text:"):
            self.delivered_completions.append(line.removeprefix("text:"))
            self.first_token_at = self.first_token_at or FIRST_TOKEN_AT
            return f"{self.request_id}/{self.model}/{line}"
        return line

    def build_error_content(self, content: str) -> str:
        return f"error:{content}"

    def build_usage_line(self, usage: Usage) -> str:
        return f"billed:{usage.prompt_tokens},{usage.completion_tokens}"


@pytest.fixture
def provider():
    return ProviderFactory(id=7, router_id=1, type=ProviderType.VLLM, model_name="vllm-model", qos_limit=10)


@pytest.fixture
def router(provider):
    return RouterFactory(id=1, name=ROUTER_NAME, type=ROUTER_TYPE, providers=[provider])


@pytest.fixture
def reservation(provider):
    return ProviderReservation(provider=provider, request_id=REQUEST_ID)


@pytest.fixture
def user():
    return AuthenticatedUserFactory(id=2, priority=UserPriority(2), without_permission=True)


@pytest.fixture
def command(user):
    return ForwardingTestCommand(payload=ForwardingTestPayload(), authenticated_user=user, authenticated_key=KeyFactory())


@pytest.fixture
def admitted_request(router):
    return AdmittedRequest(router=router, estimated_prompt_tokens=3, remaining_rate_limits=RouterRateLimitState.unlimited())


@pytest.fixture
def mock_request_admitter(admitted_request):
    request_admitter = create_autospec(RequestAdmitter, instance=True, spec_set=True)
    request_admitter.admit.return_value = admitted_request
    return request_admitter


@pytest.fixture
def mock_provider_reserver(reservation):
    provider_reserver = create_autospec(ProviderReserver, instance=True, spec_set=True)
    provider_reserver.reserve.return_value = reservation
    return provider_reserver


@pytest.fixture
def mock_provider_client():
    provider_client = create_autospec(ProviderClient, instance=True, spec_set=True)
    provider_client.forward.return_value = ProviderResponse(data=ForwardingTestData())
    return provider_client


@pytest.fixture
def mock_usage_biller():
    usage_biller = create_autospec(UsageBiller, instance=True, spec_set=True)
    usage_biller.bill.return_value = BILLED_USAGE
    return usage_biller


@pytest.fixture
def mock_usage_context():
    usage_context = create_autospec(UsageContext, instance=True, spec_set=True)
    usage_context.get_request_id.return_value = REQUEST_ID
    usage_context.elapsed_ms.side_effect = lambda at=None: TTFT_MS if at is not None else LATENCY_MS
    return usage_context


@pytest.fixture
def provider_request_forwarder(
    mock_provider_client, mock_provider_reserver, mock_request_admitter, mock_usage_biller, mock_usage_context
) -> ProviderRequestForwarder:
    return ProviderRequestForwarder(
        provider_client=mock_provider_client,
        provider_reserver=mock_provider_reserver,
        request_admitter=mock_request_admitter,
        usage_biller=mock_usage_biller,
        usage_context=mock_usage_context,
    )


async def _forward(forwarder, command):
    return await forwarder.forward(command=command, router_type=ROUTER_TYPE, endpoint=ENDPOINT)


async def _chunk_stream(*contents: str, status_code: int = 200) -> AsyncGenerator[ProviderChunkResponse]:
    for content in contents:
        yield ProviderChunkResponse(content=content, status_code=status_code)


async def _forward_stream(forwarder, command, stream_sentinel: str | None = SENTINEL):
    return await forwarder.forward_stream(
        command=command, router_type=ROUTER_TYPE, endpoint=ENDPOINT, stream_reader_type=StreamTestReader, stream_sentinel=stream_sentinel
    )


async def _stream(forwarder, command, *lines: str, stream_sentinel: str | None = SENTINEL) -> list[str]:
    forwarder.provider_client.forward_stream.return_value = _chunk_stream(*lines)
    result = await _forward_stream(forwarder, command, stream_sentinel=stream_sentinel)
    return [chunk.content async for chunk in result.chunks]


class TestForward:
    @pytest.mark.asyncio
    async def test_should_return_the_admission_error_without_reserving_a_provider_when_the_request_is_not_admitted(
        self, provider_request_forwarder, command, mock_request_admitter, mock_provider_reserver
    ):
        # Arrange
        error = RouterNotFoundError(name=ROUTER_NAME)
        mock_request_admitter.admit.return_value = error

        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert result is error
        mock_request_admitter.admit.assert_awaited_once_with(command=command, router_type=ROUTER_TYPE)
        mock_provider_reserver.reserve.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_the_billed_response_and_the_rate_limit_headers_when_the_provider_answers(
        self,
        provider_request_forwarder,
        command,
        user,
        router,
        provider,
        reservation,
        admitted_request,
        mock_provider_client,
        mock_provider_reserver,
        mock_usage_biller,
        mock_usage_context,
    ):
        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert isinstance(result, ForwardedResponse)
        assert result.response.data.usage == BILLED_USAGE
        assert result.headers == admitted_request.build_limit_headers()
        mock_provider_reserver.reserve.assert_awaited_once_with(router=router, request_id=REQUEST_ID, priority=user.priority)
        mock_provider_reserver.release.assert_awaited_once_with(reservation=reservation)
        forwarded_request = mock_provider_client.forward.call_args.kwargs["request"]
        assert forwarded_request.endpoint == ENDPOINT
        assert forwarded_request.payload == command.payload
        assert forwarded_request.id == REQUEST_ID
        mock_usage_context.record_provider.assert_called_once_with(provider_id=provider.id, provider_model_name=provider.model_name)
        mock_usage_biller.bill.assert_called_once_with(
            authenticated_user=user,
            router=router,
            provider=provider,
            estimated_prompt_tokens=3,
            completions=["world"],
            provider_usage=None,
            latency=LATENCY_MS,
        )

    @pytest.mark.asyncio
    async def test_should_bill_the_response_without_attaching_the_usage_when_the_response_has_no_data(
        self, provider_request_forwarder, command, mock_provider_client, mock_usage_biller
    ):
        # Arrange
        mock_provider_client.forward.return_value = ProviderResponse(text="hello world")

        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert isinstance(result, ForwardedResponse)
        assert result.response.data is None
        mock_usage_biller.bill.assert_called_once()

    @pytest.mark.asyncio
    async def test_should_relay_the_response_and_record_its_error_without_billing_when_the_provider_reports_a_failure(
        self,
        provider_request_forwarder,
        command,
        router,
        reservation,
        mock_request_admitter,
        mock_provider_client,
        mock_provider_reserver,
        mock_usage_biller,
        mock_usage_context,
    ):
        # Arrange
        remaining_rate_limits = RouterRateLimitState.unlimited()
        remaining_rate_limits.rpm = RpmRateLimitState(value=10, remaining=5, reset=0)
        admitted_request = AdmittedRequest(router=router, estimated_prompt_tokens=3, remaining_rate_limits=remaining_rate_limits)
        mock_request_admitter.admit.return_value = admitted_request
        provider_usage = Usage(prompt_tokens=9, completion_tokens=5, total_tokens=14)
        mock_provider_client.forward.return_value = ProviderResponse(data=ForwardingTestData(usage=provider_usage, error="server_error"))

        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert isinstance(result, ForwardedResponse)
        assert result.response.data.error == "server_error"
        assert result.response.data.usage == Usage()
        assert result.headers == admitted_request.build_limit_headers(charged=False)
        assert result.headers["x-ratelimit-remaining-requests"] == "5"
        mock_usage_context.record_error.assert_called_once_with(error="server_error")
        mock_usage_biller.bill.assert_not_called()
        mock_provider_reserver.release.assert_awaited_once_with(reservation=reservation)

    @pytest.mark.parametrize(
        "provider_error",
        [
            ProviderAdapterValidationRequestError(provider_type=ProviderType.VLLM, errors=[{"msg": "invalid"}]),
            TooBusyModelError(status_code=503, detail="busy"),
        ],
        ids=["request rejected", "provider busy"],
    )
    @pytest.mark.asyncio
    async def test_should_return_the_provider_error_without_billing_when_the_provider_call_fails(
        self, provider_request_forwarder, command, reservation, provider_error, mock_provider_client, mock_provider_reserver, mock_usage_biller
    ):
        # Arrange
        mock_provider_client.forward.return_value = provider_error

        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert result is provider_error
        mock_provider_reserver.release.assert_awaited_once_with(reservation=reservation)
        mock_usage_biller.bill.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_release_the_reservation_when_the_provider_call_raises(
        self, provider_request_forwarder, command, reservation, mock_provider_client, mock_provider_reserver
    ):
        # Arrange
        mock_provider_client.forward.side_effect = TypeError("adapter blew up while converting the response")

        # Act
        with pytest.raises(TypeError):
            await _forward(provider_request_forwarder, command)

        # Assert
        mock_provider_reserver.release.assert_awaited_once_with(reservation=reservation)

    @pytest.mark.asyncio
    async def test_should_return_the_error_without_calling_a_provider_when_no_provider_is_available(
        self, provider_request_forwarder, command, router, mock_provider_client, mock_provider_reserver
    ):
        # Arrange
        error = NoAvailableProviderError(router_id=router.id, retry_after=2)
        mock_provider_reserver.reserve.return_value = error

        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert result is error
        mock_provider_client.forward.assert_not_awaited()
        mock_provider_reserver.release.assert_not_awaited()


class TestForwardStream:
    @pytest.mark.asyncio
    async def test_should_release_the_reservation_and_return_the_error_when_the_client_refuses_to_open_the_stream(
        self, provider_request_forwarder, command, reservation, mock_provider_client, mock_provider_reserver
    ):
        # Arrange
        error = ProviderAdapterValidationRequestError(provider_type=ProviderType.VLLM, errors=[{"msg": "invalid"}])
        mock_provider_client.forward_stream.return_value = error

        # Act
        result = await _forward_stream(provider_request_forwarder, command)

        # Assert
        assert result is error
        mock_provider_reserver.release.assert_awaited_once_with(reservation=reservation)

    @pytest.mark.asyncio
    async def test_should_release_the_reservation_when_opening_the_stream_raises(
        self, provider_request_forwarder, command, reservation, mock_provider_client, mock_provider_reserver
    ):
        # Arrange
        mock_provider_client.forward_stream.side_effect = TypeError("adapter blew up while building the request")

        # Act
        with pytest.raises(TypeError):
            await _forward_stream(provider_request_forwarder, command)

        # Assert
        mock_provider_reserver.release.assert_awaited_once_with(reservation=reservation)

    @pytest.mark.asyncio
    async def test_should_return_the_stream_and_hold_the_reservation_until_it_is_consumed(
        self, provider_request_forwarder, command, reservation, admitted_request, mock_provider_client, mock_provider_reserver
    ):
        # Arrange
        mock_provider_client.forward_stream.return_value = _chunk_stream("text:hi", "end")

        # Act
        result = await _forward_stream(provider_request_forwarder, command)

        # Assert
        assert isinstance(result, ForwardedStream)
        assert result.headers == admitted_request.build_limit_headers()
        request = mock_provider_client.forward_stream.call_args.kwargs["request"]
        assert (request.id, request.endpoint, request.payload) == (REQUEST_ID, ENDPOINT, command.payload)
        mock_provider_reserver.release.assert_not_awaited()

        [chunk async for chunk in result.chunks]
        mock_provider_reserver.release.assert_awaited_once_with(reservation=reservation)


class TestForwardStreamToClient:
    @pytest.mark.asyncio
    async def test_should_relay_what_the_reader_returns_then_the_billed_usage_then_the_sentinel(self, provider_request_forwarder, command):
        # Act
        lines = await _stream(provider_request_forwarder, command, ": keep-alive", "text:hi", "end")

        # Assert
        assert lines == [": keep-alive", f"{REQUEST_ID}/{ROUTER_NAME}/text:hi", "billed:30,10", SENTINEL]

    @pytest.mark.asyncio
    async def test_should_end_with_the_billed_usage_when_the_endpoint_has_no_sentinel(self, provider_request_forwarder, command):
        # Act
        lines = await _stream(provider_request_forwarder, command, "text:hi", "end", stream_sentinel=None)

        # Assert
        assert lines[-1] == "billed:30,10"

    @pytest.mark.asyncio
    async def test_should_relay_nothing_the_provider_sends_after_the_end_of_the_stream(self, provider_request_forwarder, command, mock_usage_biller):
        # Act
        lines = await _stream(provider_request_forwarder, command, "text:hi", "end", "text:late", "end")

        # Assert
        assert lines == [f"{REQUEST_ID}/{ROUTER_NAME}/text:hi", "billed:30,10", SENTINEL]
        mock_usage_biller.bill.assert_called_once()

    @pytest.mark.parametrize("provider_lines", [("text:hi",), ()], ids=["after-a-delivery", "empty"])
    @pytest.mark.asyncio
    async def test_should_still_bill_and_end_the_stream_when_the_provider_closes_without_ending_it(
        self, provider_request_forwarder, command, mock_usage_biller, provider_lines
    ):
        # Act
        lines = await _stream(provider_request_forwarder, command, *provider_lines)

        # Assert
        assert lines[-2:] == ["billed:30,10", SENTINEL]
        mock_usage_biller.bill.assert_called_once()

    @pytest.mark.asyncio
    async def test_should_bill_the_delivered_completions_with_the_provider_usage_the_latency_and_the_ttft(
        self, provider_request_forwarder, command, user, router, provider, mock_usage_biller, mock_usage_context
    ):
        # Act
        await _stream(provider_request_forwarder, command, "text:hi", "text: there", "usage:12,5", "end")

        # Assert
        mock_usage_biller.bill.assert_called_once_with(
            authenticated_user=user,
            router=router,
            provider=provider,
            estimated_prompt_tokens=3,
            completions=["hi", " there"],
            provider_usage=Usage(prompt_tokens=12, completion_tokens=5, total_tokens=17),
            latency=LATENCY_MS,
            ttft=TTFT_MS,
        )
        mock_usage_context.elapsed_ms.assert_any_call(at=FIRST_TOKEN_AT)

    @pytest.mark.asyncio
    async def test_should_record_no_error_when_the_stream_ends_normally(self, provider_request_forwarder, command, mock_usage_context):
        # Act
        await _stream(provider_request_forwarder, command, "text:hi", "end")

        # Assert
        mock_usage_context.record_error.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_record_the_provider_error_and_still_bill_and_end_the_stream_when_the_provider_reports_a_failure(
        self, provider_request_forwarder, command, mock_usage_biller, mock_usage_context
    ):
        # Act
        lines = await _stream(provider_request_forwarder, command, "text:hi", "failed:server_error")

        # Assert
        assert lines == [f"{REQUEST_ID}/{ROUTER_NAME}/text:hi", "billed:30,10", SENTINEL]
        mock_usage_context.record_error.assert_called_once_with(error="server_error")
        mock_usage_biller.bill.assert_called_once()

    @pytest.mark.asyncio
    async def test_should_bill_no_ttft_when_no_completion_was_delivered(self, provider_request_forwarder, command, mock_usage_biller):
        # Act
        await _stream(provider_request_forwarder, command, "end")

        # Assert
        assert mock_usage_biller.bill.call_args.kwargs["ttft"] is None

    @pytest.mark.asyncio
    async def test_should_relay_the_provider_error_and_bill_nothing_when_it_fails_before_any_delivery(
        self, provider_request_forwarder, command, reservation, mock_provider_client, mock_provider_reserver, mock_usage_biller, mock_usage_context
    ):
        # Arrange
        mock_provider_client.forward_stream.return_value = _chunk_stream('{"detail": "Model is too busy"}', status_code=503)
        result = await _forward_stream(provider_request_forwarder, command)

        # Act
        chunks = [chunk async for chunk in result.chunks]

        # Assert
        assert [(chunk.content, chunk.status_code) for chunk in chunks] == [('{"detail": "Model is too busy"}', 503)]
        mock_usage_context.record_error.assert_called_once_with(error="StatusCodeModelError")
        mock_usage_biller.bill.assert_not_called()
        mock_provider_reserver.release.assert_awaited_once_with(reservation=reservation)

    @pytest.mark.asyncio
    async def test_should_bill_the_delivered_completion_without_the_provider_usage_when_the_provider_fails_mid_stream(
        self, provider_request_forwarder, command, mock_provider_client, mock_usage_biller, mock_usage_context
    ):
        # Arrange
        async def failing_stream() -> AsyncGenerator[ProviderChunkResponse]:
            yield ProviderChunkResponse(content="text:hi", status_code=200)
            yield ProviderChunkResponse(content="usage:12,9", status_code=200)  # a running count, not what was delivered
            yield ProviderChunkResponse(content='{"detail": "Model is too busy"}', status_code=503)

        mock_provider_client.forward_stream.return_value = failing_stream()
        result = await _forward_stream(provider_request_forwarder, command)

        # Act
        chunks = [chunk async for chunk in result.chunks]

        # Assert
        assert [chunk.status_code for chunk in chunks] == [200, 503]
        assert chunks[-1].content == 'error:{"detail": "Model is too busy"}'
        mock_usage_context.record_error.assert_called_once_with(error="StatusCodeModelError")
        billed = mock_usage_biller.bill.call_args.kwargs
        assert billed["completions"] == ["hi"]
        assert billed["provider_usage"] is None, "a cut stream is billed on the tokenizer count of what was delivered"

    @pytest.mark.asyncio
    async def test_should_bill_the_delivered_completion_and_release_when_the_consumer_abandons_the_stream(
        self, provider_request_forwarder, command, reservation, mock_provider_client, mock_provider_reserver, mock_usage_biller
    ):
        # Arrange
        mock_provider_client.forward_stream.return_value = _chunk_stream("text:hi", "usage:12,9", "text: there", "end")
        result = await _forward_stream(provider_request_forwarder, command)

        # Act
        await result.chunks.__anext__()
        await result.chunks.aclose()

        # Assert
        mock_usage_biller.bill.assert_called_once()
        billed = mock_usage_biller.bill.call_args.kwargs
        assert (billed["completions"], billed["provider_usage"], billed["ttft"]) == (["hi"], None, TTFT_MS)
        mock_provider_reserver.release.assert_awaited_once_with(reservation=reservation)

    @pytest.mark.asyncio
    async def test_should_bill_nothing_and_release_when_the_consumer_abandons_before_any_delivery(
        self, provider_request_forwarder, command, reservation, mock_provider_client, mock_provider_reserver, mock_usage_biller
    ):
        # Arrange
        mock_provider_client.forward_stream.return_value = _chunk_stream(": keep-alive", "text:hi", "end")
        result = await _forward_stream(provider_request_forwarder, command)

        # Act
        await result.chunks.__anext__()
        await result.chunks.aclose()

        # Assert
        mock_usage_biller.bill.assert_not_called()
        mock_provider_reserver.release.assert_awaited_once_with(reservation=reservation)

    @pytest.mark.asyncio
    async def test_should_close_the_provider_stream_when_the_consumer_abandons_the_stream(
        self, provider_request_forwarder, command, mock_provider_client
    ):
        # Arrange: a provider that never stops, so the connection is still open when the client leaves
        provider_stream_was_closed = False

        async def provider_stream() -> AsyncGenerator[ProviderChunkResponse]:
            nonlocal provider_stream_was_closed
            try:
                while True:
                    yield ProviderChunkResponse(content="text:hi", status_code=200)
            finally:
                provider_stream_was_closed = True  # where httpx releases the connection

        mock_provider_client.forward_stream.return_value = provider_stream()
        result = await _forward_stream(provider_request_forwarder, command)

        # Act
        await result.chunks.__anext__()
        await result.chunks.aclose()

        # Assert
        assert provider_stream_was_closed, "abandoning the stream must close the provider connection: without `aclosing` it stays open"
