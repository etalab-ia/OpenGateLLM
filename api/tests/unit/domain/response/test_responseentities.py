import json

from openai.types.responses import ResponseStreamEvent
from pydantic import TypeAdapter, ValidationError
import pytest

from api.domain.provider.entities import ProviderResponse
from api.domain.response.entities import CreateResponsesBody, Response, ResponsesStreamReader
from api.domain.usage.entities import PromptTokensDetails, Usage
from api.tests.integration.factories.vllm import VllmResponsesResponseFactory
from api.tests.integration.factories.vllmstreams import responses_stream_events, responses_stream_lines

MODEL_NAME = "responses-router"


def _body(**fields) -> CreateResponsesBody:
    return CreateResponsesBody(model=MODEL_NAME, input=fields.pop("input", "hello"), **fields)


def _message(*parts: dict) -> dict:
    return {"id": "msg_1", "type": "message", "role": "assistant", "status": "completed", "content": list(parts)}


def _reasoning(*texts: str) -> dict:
    return {"id": "rs_1", "type": "reasoning", "summary": [], "content": [{"type": "reasoning_text", "text": text} for text in texts]}


def _response(output: list[dict], **fields) -> Response:
    return Response(**VllmResponsesResponseFactory(output=output, **fields))


class TestCreateResponsesBodyPrompts:
    def test_should_return_the_text_input_when_input_is_a_string(self):
        # Act
        prompts = _body(input="hello").get_prompts()

        # Assert
        assert prompts == ["hello"]

    def test_should_return_the_text_of_every_message_and_part_when_input_is_a_list(self):
        # Arrange
        body = _body(
            input=[
                {"role": "user", "content": "hello"},
                {"role": "user", "content": [{"type": "input_text", "text": "world"}, {"type": "input_text", "text": "!"}]},
            ]
        )

        # Act
        prompts = body.get_prompts()

        # Assert
        assert prompts == ["hello", "world", "!"]

    def test_should_skip_what_has_no_text(self):
        # Arrange
        body = _body(
            input=[
                {"type": "function_call", "call_id": "1", "name": "get_weather", "arguments": "{}"},
                {"role": "user", "content": [{"type": "input_image", "image_url": "https://x.test/a.png"}, {"text": "hello"}]},
            ]
        )

        # Act
        prompts = body.get_prompts()

        # Assert
        assert prompts == ["hello"]

    def test_should_skip_a_message_whose_content_is_null(self):
        # Arrange
        body = _body(input=[{"role": "assistant", "content": None}, {"role": "user", "content": "hello"}])

        # Act
        prompts = body.get_prompts()

        # Assert
        assert prompts == ["hello"]

    @pytest.mark.parametrize("output", ["sunny", [{"type": "input_text", "text": "sunny"}]], ids=["text", "parts"])
    def test_should_return_the_result_of_a_tool_call(self, output):
        # Arrange
        body = _body(input=[{"role": "user", "content": "hello"}, {"type": "function_call_output", "call_id": "1", "output": output}])

        # Act
        prompts = body.get_prompts()

        # Assert
        assert prompts == ["hello", "sunny"]

    def test_should_return_the_message_texts_and_the_tool_results_when_the_input_mixes_messages_and_function_calls(self):
        # Arrange
        body = _body(
            input=[
                {"role": "user", "content": "what is the weather?"},
                {"type": "function_call", "call_id": "1", "name": "get_weather", "arguments": '{"city": "Paris"}'},
                {"type": "function_call_output", "call_id": "1", "output": "sunny"},
                {"role": "user", "content": [{"type": "input_text", "text": "and tomorrow?"}]},
            ]
        )

        # Act
        prompts = body.get_prompts()

        # Assert
        assert prompts == ["what is the weather?", "sunny", "and tomorrow?"]

    def test_should_put_the_instructions_first_when_provided(self):
        # Act
        prompts = _body(input="hello", instructions="be brief").get_prompts()

        # Assert
        assert prompts == ["be brief", "hello"]


class TestResponseUsage:
    def test_should_convert_the_provider_usage_to_the_gateway_usage(self):
        # Arrange
        usage = {"input_tokens": 12, "output_tokens": 4, "total_tokens": 16, "input_tokens_details": {"cached_tokens": 2}}

        # Act
        response = _response([_message()], usage=usage)

        # Assert
        assert response.usage.prompt_tokens == 12
        assert response.usage.completion_tokens == 4
        assert response.usage.total_tokens == 16
        assert response.usage.prompt_tokens_details.cached_tokens == 2

    def test_should_compute_the_total_tokens_when_the_provider_does_not_send_it(self):
        # Act
        response = _response([_message()], usage={"input_tokens": 12, "output_tokens": 4})

        # Assert
        assert response.usage.total_tokens == 16

    def test_should_keep_the_usage_when_it_is_already_a_gateway_usage(self):
        # Act
        response = _response([_message()], usage={"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5})

        # Assert
        assert response.usage.prompt_tokens == 3
        assert response.usage.completion_tokens == 2

    def test_should_report_no_usage_when_the_provider_sends_none(self):
        # Arrange: the gateway then bills on its own token estimation
        data = VllmResponsesResponseFactory()
        del data["usage"]

        # Act
        usage = ProviderResponse(data=Response(**data)).get_usage()

        # Assert
        assert usage is None

    @pytest.mark.parametrize(
        "provider_usage",
        [None, {}, {"input_tokens": 12}, {"input_tokens": 12, "output_tokens": None}, {"output_tokens": 4}],
        ids=["null", "empty", "without-output-tokens", "null-output-tokens", "without-input-tokens"],
    )
    def test_should_report_no_usage_when_the_provider_sends_a_null_or_partial_one(self, provider_usage):
        # Arrange
        response = _response([], usage=provider_usage, status="failed", error={"code": "server_error", "message": "failure"})

        # Act
        usage = ProviderResponse(data=response).get_usage()

        # Assert
        assert usage is None
        assert response.status == "failed"
        assert response.error.message == "failure"

    def test_should_replace_the_billed_usage_without_losing_the_provider_usage(self):
        # Arrange
        provider_usage = {
            "input_tokens": 12,
            "input_tokens_details": {"cached_tokens": 2, "cache_write_tokens": 2},
            "output_tokens": 4,
            "output_tokens_details": {"reasoning_tokens": 1},
            "total_tokens": 16,
        }
        response = _response([_message()], usage=provider_usage)
        billed = Usage(prompt_tokens=40, completion_tokens=7, total_tokens=47, cost=0.5)

        # Act
        merged = response.with_usage(billed).usage

        # Assert: the gateway fields are billed, the provider details are kept next to them
        assert (merged.prompt_tokens, merged.completion_tokens, merged.total_tokens, merged.cost) == (40, 7, 47, 0.5)
        assert merged.model_extra == {
            "input_tokens": 12,
            "output_tokens": 4,
            "input_tokens_details": {"cached_tokens": 2, "cache_write_tokens": 2},
            "output_tokens_details": {"reasoning_tokens": 1},
        }

    def test_should_keep_the_billed_usage_when_the_provider_reported_no_usage(self):
        # Arrange: a provider without usage: the gateway bills on its own estimate
        data = VllmResponsesResponseFactory()
        del data["usage"]
        response = Response(**data)
        billed = Usage(prompt_tokens=3, completion_tokens=2, total_tokens=5)

        # Act
        merged = response.with_usage(billed).usage

        # Assert
        assert (merged.prompt_tokens, merged.completion_tokens, merged.total_tokens) == (3, 2, 5)
        assert merged.model_extra == {}

    def test_should_build_the_openai_usage_with_the_provider_details_when_it_reported_them(self):
        # Arrange
        usage = Usage(
            prompt_tokens=40,
            completion_tokens=7,
            total_tokens=47,
            cost=0.5,
            prompt_tokens_details=PromptTokensDetails(cached_tokens=16),
            input_tokens=32,
            output_tokens=12,
            input_tokens_details={"cached_tokens": 16, "cache_write_tokens": 16},
            output_tokens_details={"reasoning_tokens": 3},
        )

        # Act
        as_dict = Response.build_openai_usage(usage)

        # Assert
        assert (as_dict["input_tokens"], as_dict["output_tokens"]) == (32, 12)
        assert as_dict["input_tokens_details"] == {"cached_tokens": 16, "cache_write_tokens": 16}
        assert as_dict["output_tokens_details"] == {"reasoning_tokens": 3}
        assert (as_dict["prompt_tokens"], as_dict["completion_tokens"], as_dict["total_tokens"], as_dict["cost"]) == (40, 7, 47, 0.5)

    def test_should_build_the_openai_usage_with_the_billed_input_tokens_when_the_provider_reported_zero(self):
        # Act
        as_dict = Response.build_openai_usage(Usage(prompt_tokens=40, completion_tokens=7, total_tokens=47, input_tokens=0, output_tokens=7))

        # Assert
        assert (as_dict["input_tokens"], as_dict["output_tokens"], as_dict["total_tokens"]) == (40, 7, 47)

    def test_should_build_the_openai_usage_with_the_defaults_when_the_provider_reported_no_usage(self):
        # Act
        as_dict = Response.build_openai_usage(Usage(prompt_tokens=3, completion_tokens=2, total_tokens=5))

        # Assert
        assert (as_dict["input_tokens"], as_dict["output_tokens"], as_dict["total_tokens"]) == (3, 2, 5)
        assert as_dict["input_tokens_details"] == {"cached_tokens": 0, "cache_write_tokens": 0}
        assert as_dict["output_tokens_details"] == {"reasoning_tokens": 0}


class TestResponseCompletions:
    def test_should_return_the_reasoning_then_the_text_of_the_message(self):
        # Arrange
        response = _response([_reasoning("thinking"), _message({"type": "output_text", "text": "hi", "annotations": []})])

        # Act
        completions = response.get_completions()

        # Assert
        assert completions == ["thinking", "hi"]

    def test_should_return_the_refusal_of_the_message(self):
        # Arrange
        response = _response([_message({"type": "refusal", "refusal": "no"})])

        # Act
        completions = response.get_completions()

        # Assert
        assert completions == ["no"]

    def test_should_return_the_arguments_of_a_function_call(self):
        # Arrange
        arguments = '{"city": "Paris"}'
        response = _response([{"id": "fc_1", "type": "function_call", "call_id": "1", "name": "get_weather", "arguments": arguments}])

        # Act
        completions = response.get_completions()

        # Assert
        assert completions == [arguments]

    def test_should_return_every_part_of_the_message_in_order_when_it_mixes_text_and_refusal(self):
        # Arrange
        response = _response(
            [_message({"type": "output_text", "text": "I can tell you that", "annotations": []}, {"type": "refusal", "refusal": "but not this"})]
        )

        # Act
        completions = response.get_completions()

        # Assert
        assert completions == ["I can tell you that", "but not this"]

    def test_should_return_nothing_when_the_reasoning_has_no_content(self):
        # Arrange
        response = _response([{"id": "rs_1", "type": "reasoning", "summary": []}])

        # Act
        completions = response.get_completions()

        # Assert
        assert completions == []


class TestResponseError:
    @pytest.mark.parametrize(
        "error,expected_error",
        [({"code": "server_error", "message": "failure"}, "response.failed: server_error"), (None, "response.failed")],
        ids=["with-code", "without-error"],
    )
    def test_should_describe_the_provider_error_when_the_response_failed(self, error, expected_error):
        # Arrange
        response = ProviderResponse(data=_response([], status="failed", error=error))

        # Act & Assert
        assert response.get_error() == expected_error

    @pytest.mark.parametrize("status", ["completed", "incomplete"])
    def test_should_report_no_error_when_the_response_did_not_fail(self, status):
        # Arrange
        response = ProviderResponse(data=_response([], status=status))

        # Act & Assert
        assert response.get_error() is None


def _stream_reader() -> ResponsesStreamReader:
    return ResponsesStreamReader(model="responses-router", request_id="req-1")


def _read_all(reader: ResponsesStreamReader, lines: list[str]) -> list[str]:
    """The lines the client receives, in order: what the reader relays, then the usage event it holds back."""
    relayed = []
    for line in lines:
        if (out := reader.read(line)) is not None:
            relayed.append(out)
    return relayed


def _parse_event(relayed: str) -> tuple[str, dict]:
    """An SSE event as the client sees it: `event: <type>` then `data: <json>`."""
    event_line, data_line = relayed.split("\n")
    assert event_line.startswith("event: ") and data_line.startswith("data: "), relayed
    return event_line.removeprefix("event: "), json.loads(data_line.removeprefix("data: "))


def _is_valid_openai_event(data: dict) -> bool:
    try:
        TypeAdapter(ResponseStreamEvent).validate_python(data)
    except ValidationError:
        return False
    return True


class TestResponsesStreamReader:
    def test_should_relay_each_event_as_one_event_line_and_one_data_line(self):
        # Arrange
        reader = _stream_reader()
        lines = responses_stream_lines()

        # Act: `event:` and `data:` arrive as two lines and leave as one chunk, the endpoint adds the blank line
        relayed = _read_all(reader, lines[:-2])

        # Assert
        assert len(relayed) == (len(lines) - 2) // 2
        for chunk in relayed:
            event, data = _parse_event(chunk)
            assert event == data["type"]

    def test_should_relay_the_events_unchanged_except_for_the_response_identity(self):
        # Arrange
        reader = _stream_reader()
        lines = responses_stream_lines()

        # Act
        relayed = _read_all(reader, lines[:-2])

        # Assert
        for chunk, (event, original) in zip(relayed, responses_stream_events()[:-1], strict=True):
            _, data = _parse_event(chunk)
            expected = (
                {**original, "response": {**original["response"], "id": "req-1", "model": "responses-router"}} if "response" in original else original
            )
            assert data == expected, event

    def test_should_present_the_response_under_the_router_name_and_the_request_id(self):
        # Arrange
        reader = _stream_reader()

        # Act
        _, created = _parse_event(_read_all(reader, responses_stream_lines()[:2])[0])

        # Assert: OpenAI puts the identity in `response`, never at the root of the event
        assert created["response"]["id"] == "req-1"
        assert created["response"]["model"] == "responses-router"
        assert "id" not in created
        assert "model" not in created

    def test_should_relay_only_events_the_openai_sdk_accepts(self):
        # Arrange
        reader = _stream_reader()

        # Act
        relayed = _read_all(reader, responses_stream_lines()[:-2])

        # Assert
        assert all(_is_valid_openai_event(_parse_event(chunk)[1]) for chunk in relayed)

    def test_should_collect_the_text_deltas_as_the_delivered_completions(self):
        # Arrange
        reader = _stream_reader()

        # Act
        _read_all(reader, responses_stream_lines(deltas=("Bon", "jour", " !")))

        # Assert
        assert reader.delivered_completions == ["Bon", "jour", " !"]
        assert reader.has_delivered_chunks

    def test_should_not_count_an_empty_stream_as_delivered(self):
        assert not _stream_reader().has_delivered_chunks

    def test_should_not_deliver_before_the_first_text_delta(self):
        # Arrange
        reader = _stream_reader()

        # Act: created, in_progress, output_item.added, content_part.added
        _read_all(reader, responses_stream_lines()[:8])

        # Assert
        assert reader.delivered_completions == []
        assert reader.first_token_at is None

    def test_should_take_the_first_token_time_from_the_first_text_delta(self):
        # Arrange
        reader = _stream_reader()
        lines = responses_stream_lines(deltas=("Bon", "jour"))

        # Act
        _read_all(reader, lines[:10])
        first_token_at = reader.first_token_at
        _read_all(reader, lines[10:12])

        # Assert
        assert first_token_at is not None
        assert reader.first_token_at == first_token_at

    def test_should_keep_the_terminal_event_from_the_client_and_capture_the_provider_usage(self):
        # Arrange
        reader = _stream_reader()
        lines = responses_stream_lines()

        # Act
        last_relayed = reader.read(lines[-1])

        # Assert
        assert last_relayed is None
        assert reader.provider_usage is not None
        assert (reader.provider_usage.prompt_tokens, reader.provider_usage.completion_tokens, reader.provider_usage.total_tokens) == (32, 12, 44)
        assert reader.provider_usage.prompt_tokens_details.cached_tokens == 16

    @pytest.mark.parametrize("terminal", ["response.completed", "response.incomplete", "response.failed"])
    def test_should_treat_every_terminal_event_as_the_end_of_the_stream(self, terminal):
        # Arrange
        reader = _stream_reader()

        # Act
        relayed = _read_all(reader, responses_stream_lines(terminal=terminal))

        # Assert
        assert reader.has_reached_stream_end
        assert reader.provider_usage.completion_tokens == 12
        assert all(_parse_event(chunk)[0] != terminal for chunk in relayed)

    @pytest.mark.parametrize("terminal", ["response.completed", "response.incomplete"])
    def test_should_report_no_provider_error_when_the_response_did_not_fail(self, terminal):
        # Arrange
        reader = _stream_reader()

        # Act
        _read_all(reader, responses_stream_lines(terminal=terminal))

        # Assert
        assert reader.provider_error is None

    def test_should_report_the_provider_error_code_when_the_response_failed(self):
        # Arrange
        reader = _stream_reader()

        # Act
        _read_all(reader, responses_stream_lines(terminal="response.failed"))

        # Assert
        assert reader.provider_error == "response.failed: server_error"

    def test_should_report_the_failure_without_a_code_when_the_provider_gives_none(self):
        # Arrange
        reader = _stream_reader()
        event = {"type": "response.failed", "sequence_number": 0, "response": {"status": "failed", "error": None}}

        # Act
        reader.read(f"data: {json.dumps(event)}")

        # Assert
        assert reader.provider_error == "response.failed"

    def test_should_end_the_stream_on_an_error_event_and_report_its_code(self):
        # Arrange
        reader = _stream_reader()
        lines = responses_stream_lines()[:12]  # the deltas, then the provider gives up
        error_event = {"type": "error", "sequence_number": 6, "code": "server_error", "message": "boom", "param": None}

        # Act
        _read_all(reader, lines)
        relayed = reader.read(f"data: {json.dumps(error_event)}")

        # Assert
        assert relayed is None
        assert reader.has_reached_stream_end
        assert reader.provider_error == "error: server_error"
        assert reader.provider_usage is None

    def test_should_relay_the_error_event_unchanged_as_the_last_event(self):
        # Arrange
        reader = _stream_reader()
        _read_all(reader, responses_stream_lines()[:12])
        error_event = {"type": "error", "sequence_number": 6, "code": "server_error", "message": "boom", "param": None}
        reader.read(f"data: {json.dumps(error_event)}")

        # Act
        event, data = _parse_event(reader.build_usage_line(usage=Usage(prompt_tokens=40, completion_tokens=1, total_tokens=41)))

        # Assert
        assert (event, data) == ("error", error_event)
        assert _is_valid_openai_event(data), data

    @pytest.mark.parametrize(
        "content,expected_message",
        [('{"detail": "Model is too busy"}', "Model is too busy"), ("Bad gateway", "Bad gateway"), ('{"error": "x"}', '{"error": "x"}')],
        ids=["detail", "not-json", "no-detail"],
    )
    def test_should_build_a_valid_openai_error_event_following_the_last_delivered_one(self, content, expected_message):
        # Arrange
        reader = _stream_reader()
        relayed = _read_all(reader, responses_stream_lines()[:12])
        last_sequence_number = _parse_event(relayed[-1])[1]["sequence_number"]

        # Act
        data = json.loads(reader.build_error_content(content=content))

        # Assert
        assert data == {
            "type": "error",
            "sequence_number": last_sequence_number + 1,
            "code": "server_error",
            "message": expected_message,
            "param": None,
        }
        assert _is_valid_openai_event(data), data

    def test_should_not_capture_a_usage_from_events_that_announce_it_as_null(self):
        # Arrange
        reader = _stream_reader()

        # Act: `response.created` and `response.in_progress` carry `usage: null`
        _read_all(reader, responses_stream_lines()[:4])

        # Assert
        assert reader.provider_usage is None
        assert not reader.has_reached_stream_end

    @pytest.mark.parametrize("usage", [None, {}, {"input_tokens": 12}], ids=["null", "empty", "partial"])
    def test_should_report_no_usage_when_the_terminal_event_carries_a_null_or_partial_one(self, usage):
        # Arrange
        reader = _stream_reader()

        # Act
        _read_all(reader, responses_stream_lines(usage=usage))

        # Assert
        assert reader.has_reached_stream_end
        assert reader.provider_usage is None

    def test_should_relay_an_unparseable_line_untouched_without_counting_it_as_delivered(self):
        # Arrange
        reader = _stream_reader()

        # Act / Assert
        assert reader.read(": keep-alive") == ": keep-alive"
        assert reader.read("data: {not json") == "data: {not json"
        assert not reader.has_delivered_chunks

    @pytest.mark.parametrize("terminal", ["response.completed", "response.incomplete", "response.failed"])
    def test_should_rebuild_the_terminal_event_as_a_valid_openai_event_with_the_billed_usage(self, terminal):
        # Arrange
        reader = _stream_reader()
        events = responses_stream_events(terminal=terminal)
        _read_all(reader, responses_stream_lines(terminal=terminal))
        billed = Usage(prompt_tokens=40, completion_tokens=7, total_tokens=47, cost=0.5)

        # Act
        event, data = _parse_event(reader.build_usage_line(usage=billed))

        # Assert
        original = events[-1][1]
        assert event == terminal == data["type"]
        assert data["sequence_number"] == original["sequence_number"]
        assert data["response"]["id"] == "req-1"
        assert data["response"]["model"] == "responses-router"
        assert data["response"]["status"] == original["response"]["status"]
        assert data["response"]["output"] == original["response"]["output"]
        assert _is_valid_openai_event(data), data

    def test_should_keep_the_incomplete_reason_and_the_error_in_the_rebuilt_event(self):
        # Arrange
        incomplete, failed = _stream_reader(), _stream_reader()
        _read_all(incomplete, responses_stream_lines(terminal="response.incomplete"))
        _read_all(failed, responses_stream_lines(terminal="response.failed"))

        # Act
        _, incomplete_data = _parse_event(incomplete.build_usage_line(usage=Usage()))
        _, failed_data = _parse_event(failed.build_usage_line(usage=Usage()))

        # Assert
        assert incomplete_data["response"]["incomplete_details"] == {"reason": "max_output_tokens"}
        assert failed_data["response"]["error"]["code"] == "server_error"

    def test_should_expose_the_billed_usage_with_both_the_openai_and_the_gateway_names(self):
        # Arrange
        reader = _stream_reader()
        _read_all(reader, responses_stream_lines())
        billed = Usage(prompt_tokens=40, completion_tokens=7, total_tokens=47, cost=0.5)

        # Act
        _, data = _parse_event(reader.build_usage_line(usage=billed))

        # Assert
        usage = data["response"]["usage"]
        assert (usage["input_tokens"], usage["output_tokens"]) == (32, 12)
        assert usage["total_tokens"] == 47
        assert (usage["prompt_tokens"], usage["completion_tokens"]) == (40, 7)
        assert usage["cost"] == 0.5
        assert "impacts" in usage

    def test_should_end_on_an_incomplete_response_when_the_provider_closes_without_a_terminal_event(self):
        # Arrange: the provider closes after the first text delta
        reader = _stream_reader()
        relayed = _read_all(reader, responses_stream_lines()[:10])

        # Act
        event, data = _parse_event(reader.build_usage_line(usage=Usage(prompt_tokens=3, completion_tokens=1, total_tokens=4)))

        # Assert
        assert event == data["type"] == "response.incomplete"
        assert data["sequence_number"] == _parse_event(relayed[-1])[1]["sequence_number"] + 1
        assert data["response"]["status"] == "incomplete"
        assert data["response"]["created_at"] == 1, "the response announced by `response.created` is the one that ends"
        assert data["response"]["id"] == "req-1"
        assert data["response"]["model"] == "responses-router"
        assert data["response"]["usage"]["input_tokens"] == 3
        assert _is_valid_openai_event(data), data

    def test_should_end_on_a_valid_incomplete_response_when_the_provider_sent_no_event(self):
        # Arrange
        reader = _stream_reader()

        # Act
        event, data = _parse_event(reader.build_usage_line(usage=Usage(prompt_tokens=3, total_tokens=3)))

        # Assert
        assert event == data["type"] == "response.incomplete"
        assert data["sequence_number"] == 0
        assert data["response"]["id"] == "req-1"
        assert data["response"]["usage"]["input_tokens"] == 3
        assert _is_valid_openai_event(data), data
