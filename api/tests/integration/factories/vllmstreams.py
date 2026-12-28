"""vLLM streams as captured on the wire, for the tests of the gateway that relays them.

The response factories in `vllm.py` build one JSON body; a stream is an ordered sequence of SSE events whose
`sequence_number`, item ids and final usage must agree, so it is written out by hand.
"""

import json

RESPONSES_STREAM_USAGE = {
    "input_tokens": 32,
    "input_tokens_details": {"cached_tokens": 16, "cache_write_tokens": 16},
    "output_tokens": 12,
    "output_tokens_details": {"reasoning_tokens": 0},
    "total_tokens": 44,
}
RESPONSES_STREAM_PROVIDER_MODEL = "provider/internal-model"
RESPONSES_STREAM_PROVIDER_ID = "resp_provider0001"

# what vLLM adds to the final response of a stream that did not complete
_TERMINAL_EXTRA_FIELDS = {
    "incomplete": {"incomplete_details": {"reason": "max_output_tokens"}},
    "failed": {"error": {"code": "server_error", "message": "boom"}},
}


def _responses_stream_response(status: str, output: list[dict], usage: dict | None, **fields) -> dict:
    return {
        "id": RESPONSES_STREAM_PROVIDER_ID,
        "object": "response",
        "created_at": 1,
        "model": RESPONSES_STREAM_PROVIDER_MODEL,
        "output": output,
        "parallel_tool_calls": True,
        "tool_choice": "none",
        "tools": [],
        "status": status,
        "usage": usage,
        **fields,
    }


def responses_stream_events(
    deltas: tuple[str, ...] = ("Bonjour", " !"),
    terminal: str = "response.completed",
    usage: dict | None = RESPONSES_STREAM_USAGE,
) -> list[tuple[str, dict]]:
    """The events of a vLLM `/v1/responses` stream, as captured: `usage` only lives in `response.usage` of the terminal event."""
    text = "".join(deltas)
    message = {
        "id": "msg_1",
        "type": "message",
        "role": "assistant",
        "status": "completed",
        "content": [{"type": "output_text", "text": text, "annotations": []}],
    }
    in_progress = _responses_stream_response("in_progress", [], None)
    events: list[tuple[str, dict]] = [
        ("response.created", {"type": "response.created", "response": in_progress}),
        ("response.in_progress", {"type": "response.in_progress", "response": in_progress}),
        (
            "response.output_item.added",
            {"type": "response.output_item.added", "output_index": 0, "item": {**message, "status": "in_progress", "content": []}},
        ),
        (
            "response.content_part.added",
            {
                "type": "response.content_part.added",
                "item_id": "msg_1",
                "output_index": 0,
                "content_index": 0,
                "part": {"type": "output_text", "text": "", "annotations": []},
            },
        ),
    ]
    events += [
        (
            "response.output_text.delta",
            {"type": "response.output_text.delta", "item_id": "msg_1", "output_index": 0, "content_index": 0, "delta": delta, "logprobs": []},
        )
        for delta in deltas
    ]
    events += [
        (
            "response.output_text.done",
            {"type": "response.output_text.done", "item_id": "msg_1", "output_index": 0, "content_index": 0, "text": text, "logprobs": []},
        ),
        (
            "response.content_part.done",
            {
                "type": "response.content_part.done",
                "item_id": "msg_1",
                "output_index": 0,
                "content_index": 0,
                "part": {"type": "output_text", "text": text, "annotations": []},
            },
        ),
        ("response.output_item.done", {"type": "response.output_item.done", "output_index": 0, "item": message}),
    ]
    status = terminal.removeprefix("response.")
    extra = _TERMINAL_EXTRA_FIELDS.get(status, {})
    events.append((terminal, {"type": terminal, "response": _responses_stream_response(status, [message], usage, **extra)}))
    return [(event, {**data, "sequence_number": number}) for number, (event, data) in enumerate(events)]


def responses_stream_lines(**kwargs) -> list[str]:
    """What the gateway reads from the provider: the `event:` and `data:` lines, blank separators already dropped."""
    return [line for event, data in responses_stream_events(**kwargs) for line in (f"event: {event}", f"data: {json.dumps(data)}")]


def responses_stream_body(**kwargs) -> str:
    """The same stream as the provider writes it on the wire."""
    return "".join(f"event: {event}\ndata: {json.dumps(data)}\n\n" for event, data in responses_stream_events(**kwargs))
