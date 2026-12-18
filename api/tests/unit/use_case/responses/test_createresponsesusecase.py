from collections.abc import AsyncGenerator
import json
from unittest.mock import AsyncMock, create_autospec

import pytest

from api.domain.model import ModelEnvironmentalImpactsComputer, ModelTokenizer
from api.domain.provider import ProviderClient
from api.domain.provider.entities import ProviderChunkResponse, ProviderEndpoint, ProviderResponse, ProviderType
from api.domain.provider.errors import NoAvailableProviderError, ProviderAdapterValidationRequestError
from api.domain.response.entities import CreateResponsesBody, Response
from api.domain.router import ProviderReservation, RouterRateLimiter, RouterRepository
from api.domain.router.entities import RouterRateLimitState, RouterType
from api.domain.usage import UsageContext, UsageRepository
from api.domain.usage.entities import EnvironmentalImpacts
from api.tests.integration.factories.vllm import VllmResponsesResponseFactory, responses_stream_lines
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory, ProviderFactory, RouterFactory
from api.use_cases.responses import (
    CreateResponsesCommand,
    CreateResponsesStreamUseCaseSuccess,
    CreateResponsesUseCase,
    CreateResponsesUseCaseSuccess,
)
from api.use_cases.services import ProviderReserver

MODEL_NAME = "responses-router"
REQUEST_ID = "req-123"


@pytest.fixture
def mock_model_tokenizer():
    tokenizer = create_autospec(ModelTokenizer, instance=True, spec_set=True)
    tokenizer.compute_tokens.side_effect = lambda texts: len(texts)
    return tokenizer


@pytest.fixture
def mock_usage_recorder():
    usage_recorder = create_autospec(UsageContext, instance=True, spec_set=True)
    usage_recorder.get_request_id.return_value = REQUEST_ID
    return usage_recorder


@pytest.fixture
def provider():
    return ProviderFactory(id=7, router_id=1, qos_limit=10)


@pytest.fixture
def router(provider):
    return RouterFactory(id=1, name=MODEL_NAME, type=RouterType.TEXT_GENERATION, providers=[provider])


@pytest.fixture
def make_command():
    def _make(*, stream: bool = False, admin: bool = True):
        fields = {"stream": True} if stream else {}
        return CreateResponsesCommand(
            payload=CreateResponsesBody(model=MODEL_NAME, input="hello", **fields),
            authenticated_user=AuthenticatedUserFactory(id=1, admin=True) if admin else AuthenticatedUserFactory(without_permission=True),
            authenticated_key=KeyFactory(),
        )

    return _make


@pytest.fixture
def use_case(mock_model_tokenizer, mock_usage_recorder) -> CreateResponsesUseCase:
    return CreateResponsesUseCase(
        model_environmental_impacts_computer=create_autospec(ModelEnvironmentalImpactsComputer, instance=True, spec_set=True),
        model_tokenizer=mock_model_tokenizer,
        provider_client=create_autospec(ProviderClient, instance=True, spec_set=True),
        provider_reserver=create_autospec(ProviderReserver, instance=True, spec_set=True),
        router_rate_limiter=create_autospec(RouterRateLimiter, instance=True, spec_set=True),
        router_repository=create_autospec(RouterRepository, instance=True, spec_set=True),
        usage_context=mock_usage_recorder,
        usage_repository=create_autospec(UsageRepository, instance=True, spec_set=True),
    )


async def _chunk_stream(*contents: str, status_code: int = 200) -> AsyncGenerator[ProviderChunkResponse]:
    for content in contents:
        yield ProviderChunkResponse(content=content, status_code=status_code)


def _provider_lines(**kwargs) -> AsyncGenerator[ProviderChunkResponse]:
    """What the provider client yields: one chunk per `event:` or `data:` line, blank separators dropped."""
    return _chunk_stream(*responses_stream_lines(**kwargs))


async def _collect(result: CreateResponsesStreamUseCaseSuccess) -> list[ProviderChunkResponse]:
    return [chunk async for chunk in result.chunks]


def _terminal_data(chunks: list[ProviderChunkResponse]) -> dict:
    """The last data the client receives."""
    data_chunks = [chunk.content for chunk in chunks if "data: " in chunk.content]
    return json.loads(data_chunks[-1].split("data: ", 1)[1])


class TestCreateResponsesUseCase:
    def test_should_use_text_generation_router_type(self):
        assert CreateResponsesUseCase.ROUTER_TYPE == RouterType.TEXT_GENERATION

    def test_should_use_responses_endpoint(self):
        assert CreateResponsesUseCase.ENDPOINT == ProviderEndpoint.RESPONSES


class TestCreateResponsesUseCaseExecute:
    @pytest.fixture(autouse=True)
    def mock_collaborator_methods(self, use_case, router, provider):
        use_case._get_usable_router = AsyncMock(return_value=router)
        use_case._get_remaining_rate_limits = AsyncMock(return_value=RouterRateLimitState.unlimited())
        use_case._forward_request_to_provider = AsyncMock(return_value=ProviderResponse(data=Response(**VllmResponsesResponseFactory())))
        use_case.provider_reserver.reserve.return_value = ProviderReservation(provider=provider, request_id=REQUEST_ID)
        use_case.provider_client.forward_stream = AsyncMock(return_value=_provider_lines())
        use_case.model_environmental_impacts_computer.compute.return_value = EnvironmentalImpacts(kWh=1.0, kgCO2eq=2.0)

    @pytest.mark.asyncio
    async def test_should_forward_a_non_stream_request_through_the_parent_flow(self, use_case, make_command):
        # Act
        result = await use_case.execute(command=make_command())

        # Assert
        assert isinstance(result, CreateResponsesUseCaseSuccess)
        use_case._forward_request_to_provider.assert_awaited_once()
        use_case.provider_client.forward_stream.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_stream_success_and_hold_the_admission_until_the_stream_is_consumed(self, use_case, make_command, provider):
        # Act
        result = await use_case.execute(command=make_command(stream=True))

        # Assert
        assert isinstance(result, CreateResponsesStreamUseCaseSuccess)
        use_case._forward_request_to_provider.assert_not_awaited()
        forwarded_request = use_case.provider_client.forward_stream.call_args.kwargs["request"]
        assert forwarded_request.id == REQUEST_ID
        assert forwarded_request.endpoint == ProviderEndpoint.RESPONSES
        use_case.usage_context.record_provider.assert_called_once_with(provider_id=provider.id, provider_model_name=provider.model_name)
        use_case.provider_reserver.release.assert_not_awaited()

        await _collect(result)
        use_case.provider_reserver.release.assert_awaited_once_with(reservation=ProviderReservation(provider=provider, request_id=REQUEST_ID))

    @pytest.mark.asyncio
    async def test_should_return_no_available_provider_when_the_stream_admission_is_full(self, use_case, make_command, router):
        # Arrange
        error = NoAvailableProviderError(router_id=router.id, retry_after=2)
        use_case.provider_reserver.reserve.return_value = error

        # Act
        result = await use_case.execute(command=make_command(stream=True))

        # Assert
        assert result is error
        use_case.provider_client.forward_stream.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_the_error_when_the_provider_client_refuses_to_open_the_stream(self, use_case, make_command, provider):
        # Arrange
        error = ProviderAdapterValidationRequestError(provider_type=ProviderType.VLLM, errors=[{"msg": "invalid"}])
        use_case.provider_client.forward_stream.return_value = error

        # Act
        result = await use_case.execute(command=make_command(stream=True))

        # Assert
        assert result is error
        use_case.provider_reserver.release.assert_awaited_once_with(reservation=ProviderReservation(provider=provider, request_id=REQUEST_ID))

    @pytest.mark.asyncio
    async def test_should_release_the_reservation_when_opening_the_stream_raises(self, use_case, make_command, provider):
        # Arrange
        use_case.provider_client.forward_stream.side_effect = TypeError("adapter blew up while building the request")

        # Act
        with pytest.raises(TypeError):
            await use_case.execute(command=make_command(stream=True))

        # Assert
        use_case.provider_reserver.release.assert_awaited_once_with(reservation=ProviderReservation(provider=provider, request_id=REQUEST_ID))


class TestCreateResponsesUseCaseStream:
    @pytest.fixture(autouse=True)
    def mock_collaborator_methods(self, use_case, router, provider):
        use_case._get_usable_router = AsyncMock(return_value=router)
        use_case._get_remaining_rate_limits = AsyncMock(return_value=RouterRateLimitState.unlimited())
        use_case.provider_reserver.reserve.return_value = ProviderReservation(provider=provider, request_id=REQUEST_ID)
        use_case.provider_client.forward_stream = AsyncMock(return_value=_provider_lines())
        use_case.model_environmental_impacts_computer.compute.return_value = EnvironmentalImpacts(kWh=1.0, kgCO2eq=2.0)

    async def _stream(self, use_case, make_command, admin: bool = True) -> list[ProviderChunkResponse]:
        return await _collect(await use_case.execute(command=make_command(stream=True, admin=admin)))

    @pytest.mark.asyncio
    async def test_should_stamp_the_response_with_the_request_id_and_the_router_name(self, use_case, make_command):
        # Act
        chunks = await self._stream(use_case, make_command)

        # Assert
        first = json.loads(chunks[0].content.split("data: ", 1)[1])
        assert first["response"]["id"] == REQUEST_ID
        assert first["response"]["model"] == MODEL_NAME
        assert _terminal_data(chunks)["response"]["id"] == REQUEST_ID
        assert _terminal_data(chunks)["response"]["model"] == MODEL_NAME

    @pytest.mark.asyncio
    async def test_should_keep_the_ids_of_the_output_items_so_that_deltas_still_match_their_item(self, use_case, make_command):
        # Act
        chunks = await self._stream(use_case, make_command)

        # Assert
        events = [json.loads(chunk.content.split("data: ", 1)[1]) for chunk in chunks if "data: " in chunk.content]
        item_ids = {event["item"]["id"] for event in events if "item" in event} | {event["item_id"] for event in events if "item_id" in event}
        terminal = _terminal_data(chunks)
        assert {terminal["response"]["output"][0]["id"]} == item_ids == {"msg_1"}

    @pytest.mark.asyncio
    async def test_should_end_with_the_terminal_event_carrying_the_billed_usage(self, use_case, make_command, mock_usage_recorder):
        # Act
        chunks = await self._stream(use_case, make_command)

        # Assert
        terminal = _terminal_data(chunks)
        assert terminal["type"] == "response.completed"
        assert terminal["response"]["status"] == "completed"
        assert terminal["response"]["output"][0]["content"][0]["text"] == "Bonjour !"
        usage = terminal["response"]["usage"]
        assert (usage["input_tokens"], usage["output_tokens"], usage["total_tokens"]) == (32, 12, 44)
        assert (usage["prompt_tokens"], usage["completion_tokens"]) == (32, 12)
        assert [chunk.status_code for chunk in chunks] == [200] * len(chunks)

    @pytest.mark.asyncio
    async def test_should_bill_the_provider_usage_and_charge_the_rate_limits(self, use_case, make_command, mock_usage_recorder):
        # Act: admins are not charged against the router limits
        await self._stream(use_case, make_command, admin=False)

        # Assert
        mock_usage_recorder.record_usage.assert_called_once()
        recorded = mock_usage_recorder.record_usage.call_args.kwargs["usage"]
        assert (recorded.prompt_tokens, recorded.completion_tokens) == (32, 12)
        use_case.usage_repository.save_record.assert_called_once_with(record=mock_usage_recorder.get_record.return_value)
        use_case.router_rate_limiter.update_rate_limit_state.assert_called_once()
        mock_usage_recorder.record_error.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_count_the_delivered_text_when_the_provider_reports_no_usage(self, use_case, make_command, mock_usage_recorder):
        # Arrange
        use_case.provider_client.forward_stream.return_value = _provider_lines(usage=None, deltas=("Bon", "jour"))

        # Act
        chunks = await self._stream(use_case, make_command)

        # Assert: the estimated prompt (1 text) and one token per delta text with the mocked tokenizer
        recorded = mock_usage_recorder.record_usage.call_args.kwargs["usage"]
        assert recorded.prompt_tokens == 1
        assert recorded.completion_tokens == 2
        assert _terminal_data(chunks)["response"]["usage"]["input_tokens"] == 1

    @pytest.mark.asyncio
    @pytest.mark.parametrize("terminal", ["response.incomplete", "response.failed"])
    async def test_should_end_and_bill_when_the_stream_ends_on_a_non_completed_event(self, use_case, make_command, mock_usage_recorder, terminal):
        # Arrange
        use_case.provider_client.forward_stream.return_value = _provider_lines(terminal=terminal)

        # Act
        chunks = await self._stream(use_case, make_command)

        # Assert
        assert _terminal_data(chunks)["type"] == terminal
        assert _terminal_data(chunks)["response"]["usage"]["output_tokens"] == 12
        recorded = mock_usage_recorder.record_usage.call_args.kwargs["usage"]
        assert recorded.completion_tokens == 12

    @pytest.mark.asyncio
    async def test_should_add_nothing_after_the_terminal_event(self, use_case, make_command):
        # Arrange: a provider that keeps talking after the end of the response
        use_case.provider_client.forward_stream.return_value = _chunk_stream(
            *responses_stream_lines(), "event: response.output_text.delta", 'data: {"type": "response.output_text.delta", "delta": "late"}'
        )

        # Act
        chunks = await self._stream(use_case, make_command)

        # Assert
        assert _terminal_data(chunks)["type"] == "response.completed"
        assert sum('"response.completed"' in chunk.content for chunk in chunks) == 1

    @pytest.mark.asyncio
    async def test_should_relay_an_unparseable_line_untouched_and_keep_it_out_of_the_usage(self, use_case, make_command, mock_usage_recorder):
        # Arrange
        use_case.provider_client.forward_stream.return_value = _chunk_stream(": keep-alive", *responses_stream_lines(usage=None, deltas=("Bon",)))

        # Act
        chunks = await self._stream(use_case, make_command)

        # Assert
        assert chunks[0].content == ": keep-alive"
        assert mock_usage_recorder.record_usage.call_args.kwargs["usage"].completion_tokens == 1

    @pytest.mark.asyncio
    async def test_should_measure_the_ttft_from_the_first_text_delta(self, use_case, make_command, mock_usage_recorder):
        # Act
        await self._stream(use_case, make_command)

        # Assert
        mock_usage_recorder.elapsed_ms.assert_called()

    @pytest.mark.asyncio
    async def test_should_stop_the_stream_and_forward_the_error_when_the_provider_fails(self, use_case, make_command, mock_usage_recorder):
        # Arrange
        use_case.provider_client.forward_stream.return_value = _chunk_stream('{"detail": "Model is too busy"}', status_code=503)

        # Act
        chunks = await self._stream(use_case, make_command)

        # Assert
        assert len(chunks) == 1
        assert chunks[0].status_code == 503
        mock_usage_recorder.record_error.assert_called_once_with(error="StatusCodeModelError")
        mock_usage_recorder.record_usage.assert_not_called()
        use_case.router_rate_limiter.update_rate_limit_state.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_record_the_delivered_tokens_when_the_provider_fails_mid_stream(self, use_case, make_command, mock_usage_recorder):
        # Arrange
        async def failing_stream() -> AsyncGenerator[ProviderChunkResponse]:
            for line in responses_stream_lines()[:10]:  # up to the first text delta
                yield ProviderChunkResponse(content=line, status_code=200)
            yield ProviderChunkResponse(content='{"detail": "Model is too busy"}', status_code=503)

        use_case.provider_client.forward_stream.return_value = failing_stream()

        # Act
        chunks = await self._stream(use_case, make_command)

        # Assert
        assert chunks[-1].status_code == 503
        assert not any('"response.completed"' in chunk.content for chunk in chunks), "an error chunk must not be followed by a terminal event"
        mock_usage_recorder.record_error.assert_called_once_with(error="StatusCodeModelError")
        recorded = mock_usage_recorder.record_usage.call_args.kwargs["usage"]
        assert recorded.completion_tokens == 1, "the delta the client already received must be billed"

    @pytest.mark.asyncio
    async def test_should_close_the_provider_stream_when_the_consumer_abandons_the_stream(self, use_case, make_command):
        # Arrange: a provider that never stops, so the connection is still open when the client leaves
        provider_stream_was_closed = False

        async def provider_stream() -> AsyncGenerator[ProviderChunkResponse]:
            nonlocal provider_stream_was_closed
            try:
                while True:
                    yield ProviderChunkResponse(content="data: " + json.dumps({"type": "response.output_text.delta", "delta": "hi"}), status_code=200)
            finally:
                provider_stream_was_closed = True

        use_case.provider_client.forward_stream.return_value = provider_stream()
        result = await use_case.execute(command=make_command(stream=True))

        # Act
        await result.chunks.__anext__()
        await result.chunks.aclose()

        # Assert
        assert provider_stream_was_closed

    @pytest.mark.asyncio
    async def test_should_record_the_delivered_tokens_and_release_when_the_consumer_abandons_the_stream(
        self, use_case, make_command, mock_usage_recorder, provider
    ):
        # Arrange
        use_case.provider_client.forward_stream.return_value = _provider_lines(usage=None, deltas=("Bon", "jour"))
        result = await use_case.execute(command=make_command(stream=True))

        # Act: read up to the first text delta, then drop the generator before the terminal event
        for _ in range(5):
            await result.chunks.__anext__()
        await result.chunks.aclose()

        # Assert
        mock_usage_recorder.record_usage.assert_called_once()
        assert mock_usage_recorder.record_usage.call_args.kwargs["usage"].completion_tokens >= 1
        use_case.provider_reserver.release.assert_awaited_once_with(reservation=ProviderReservation(provider=provider, request_id=REQUEST_ID))
