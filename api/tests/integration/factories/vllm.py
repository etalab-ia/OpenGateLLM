from http import HTTPMethod
import json
import random

import factory
from faker import Faker

from api.infrastructure.http import HttpProviderRequest

fake = Faker()


# Formatted request factories
class VllmFormattedModelRequestFactory(factory.DictFactory):
    class Meta:
        model = HttpProviderRequest

    method = factory.Faker("random_element", elements=list(HTTPMethod))
    url = factory.Faker("url")
    body = factory.LazyFunction(lambda: {})
    form = factory.LazyFunction(lambda: {})
    files = factory.LazyFunction(lambda: {})

    class Params:
        models = factory.Trait(
            method=HTTPMethod.GET,
            endpoint="/v1/models",
        )


# Response factories
class VllmAudioTranscriptionsResponseFactory(factory.DictFactory):
    _status_code = 200

    # body
    text = fake.paragraph()
    usage = {"type": "duration", "seconds": 372}


class VllmChatCompletionsResponseFactory(factory.DictFactory):
    class Meta:
        exclude = ["model_id"]

    _status_code = 200

    # parameters
    model_id = factory.Faker("bothify", text="????/???-?#")

    # body
    choices = factory.LazyAttribute(
        lambda self: [
            {
                "finish_reason": "stop",
                "index": 0,
                "logprobs": None,
                "message": {
                    "annotations": None,
                    "audio": None,
                    "content": fake.paragraph(),
                    "function_call": None,
                    "reasoning": fake.paragraph(),
                    "refusal": None,
                    "role": "assistant",
                    "tool_calls": [],
                },
                "stop_reason": None,
                "token_ids": None,
            }
        ]
    )
    created = factory.LazyFunction(lambda: int(fake.unix_time()))
    id = factory.Faker("bothify", text="chatcmpl-???###")
    kv_transfer_params = None
    model = factory.LazyAttribute(lambda self: self.model_id)
    object = "chat.completion"
    prompt_logprobs = None
    prompt_token_ids = None
    service_tier = None
    system_fingerprint = None
    usage = {"completion_tokens": 56, "prompt_tokens": 9, "prompt_tokens_details": None, "total_tokens": 65}


class VllmResponsesResponseFactory(factory.DictFactory):
    _status_code = 200

    # body
    id = factory.Faker("bothify", text="resp_???###")
    object = "response"
    created_at = factory.LazyFunction(lambda: int(fake.unix_time()))
    model = factory.Faker("bothify", text="????/???-?#")
    status = "completed"
    parallel_tool_calls = True
    tool_choice = "auto"
    tools = factory.LazyFunction(lambda: [])
    output = factory.LazyFunction(
        lambda: [
            {
                "id": "rs_1",
                "type": "reasoning",
                "summary": [],
                "content": [{"type": "reasoning_text", "text": fake.sentence()}],
            },
            {
                "id": "msg_1",
                "type": "message",
                "role": "assistant",
                "status": "completed",
                "content": [{"type": "output_text", "text": fake.paragraph(), "annotations": []}],
            },
        ]
    )
    usage = factory.LazyFunction(
        lambda: {
            "input_tokens": 9,
            "output_tokens": 56,
            "total_tokens": 65,
            "input_tokens_details": {"cached_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        }
    )


RESPONSES_STREAM_USAGE = {
    "input_tokens": 32,
    "input_tokens_details": {"cached_tokens": 16, "cache_write_tokens": 16},
    "output_tokens": 12,
    "output_tokens_details": {"reasoning_tokens": 0},
    "total_tokens": 44,
}
RESPONSES_STREAM_PROVIDER_MODEL = "provider/internal-model"
RESPONSES_STREAM_PROVIDER_ID = "resp_provider0001"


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
    message = {"id": "msg_1", "type": "message", "role": "assistant", "status": "completed", "content": [{"type": "output_text", "text": text, "annotations": []}]}  # fmt: skip
    in_progress = _responses_stream_response("in_progress", [], None)
    events: list[tuple[str, dict]] = [
        ("response.created", {"type": "response.created", "response": in_progress}),
        ("response.in_progress", {"type": "response.in_progress", "response": in_progress}),
        (
            "response.output_item.added",
            {"type": "response.output_item.added", "output_index": 0, "item": {**message, "status": "in_progress", "content": []}},
        ),  # fmt: skip
        (
            "response.content_part.added",
            {
                "type": "response.content_part.added",
                "item_id": "msg_1",
                "output_index": 0,
                "content_index": 0,
                "part": {"type": "output_text", "text": "", "annotations": []},
            },
        ),  # fmt: skip
    ]
    events += [
        (
            "response.output_text.delta",
            {"type": "response.output_text.delta", "item_id": "msg_1", "output_index": 0, "content_index": 0, "delta": delta, "logprobs": []},
        )  # fmt: skip
        for delta in deltas
    ]
    events += [
        (
            "response.output_text.done",
            {"type": "response.output_text.done", "item_id": "msg_1", "output_index": 0, "content_index": 0, "text": text, "logprobs": []},
        ),  # fmt: skip
        (
            "response.content_part.done",
            {
                "type": "response.content_part.done",
                "item_id": "msg_1",
                "output_index": 0,
                "content_index": 0,
                "part": {"type": "output_text", "text": text, "annotations": []},
            },
        ),  # fmt: skip
        ("response.output_item.done", {"type": "response.output_item.done", "output_index": 0, "item": message}),
    ]
    status = terminal.removeprefix("response.")
    extra = {"incomplete_details": {"reason": "max_output_tokens"}} if status == "incomplete" else {}
    extra = {"error": {"code": "server_error", "message": "boom"}} if status == "failed" else extra
    events.append((terminal, {"type": terminal, "response": _responses_stream_response(status, [message], usage, **extra)}))
    return [(event, {**data, "sequence_number": number}) for number, (event, data) in enumerate(events)]


def responses_stream_lines(**kwargs) -> list[str]:
    """What the gateway reads from the provider: the `event:` and `data:` lines, blank separators already dropped."""
    return [line for event, data in responses_stream_events(**kwargs) for line in (f"event: {event}", f"data: {json.dumps(data)}")]


def responses_stream_body(**kwargs) -> str:
    """The same stream as the provider writes it on the wire."""
    return "".join(f"event: {event}\ndata: {json.dumps(data)}\n\n" for event, data in responses_stream_events(**kwargs))


class VllmEmbeddingsResponseFactory(factory.DictFactory):
    class Meta:
        exclude = ["dimensions"]

    _status_code = 200

    # parameters
    dimensions: int = 1024

    # body
    data = factory.LazyAttribute(
        lambda self: [
            {
                "embedding": [fake.pyfloat(min_value=-1, max_value=1, right_digits=6) for _ in range(self.dimensions)],
                "index": 0,
                "object": "embedding",
            }
        ]
    )
    model = factory.Faker("bothify", text="????/???-?#")
    object = "list"
    usage = {"prompt_tokens": 6, "total_tokens": 6}


class VllmModelsResponseFactory(factory.DictFactory):
    class Meta:
        exclude = ["max_context_length", "model_id", "extra_fields"]

    _status_code = 200

    # parameters
    max_context_length = factory.Faker("random_int", min=1024, max=131072)
    model_id = factory.Faker("bothify", text="????/???-?#")

    object = "list"
    data = factory.LazyAttribute(
        lambda self: [
            {
                "id": self.model_id,
                "object": "model",
                "created": 1773657692,
                "owned_by": "vllm",
                "root": self.model_id,
                "parent": None,
                "max_model_len": self.max_context_length,
                "permission": [
                    {
                        "id": "modelperm-aa05efd5693dcdcf",
                        "object": "model_permission",
                        "created": 1773657692,
                        "allow_create_engine": False,
                        "allow_sampling": True,
                        "allow_logprobs": True,
                        "allow_search_indices": False,
                        "allow_view": True,
                        "allow_fine_tuning": False,
                        "organization": "*",
                        "group": None,
                        "is_blocking": False,
                    }
                ],
            },
        ]
    )


class VllmRerankResponseFactory(factory.DictFactory):
    class Meta:
        exclude = ["count", "top_n", "indices", "relevance_scores", "documents"]

    _status_code = 200

    # parameters
    count = 3
    top_n = None
    documents = factory.LazyAttribute(lambda self: [fake.sentence() for _ in range(self.count)])
    relevance_scores = factory.LazyAttribute(lambda self: [fake.pyfloat(min_value=0, max_value=1, right_digits=9) for _ in range(self.count)])
    indices = factory.LazyAttribute(lambda self: random.sample(range(self.count), self.count))

    # body
    id = factory.Faker("bothify", text="score-?????")
    model = factory.Faker("bothify", text="????/???-?#")
    usage = factory.LazyAttribute(lambda self: {"prompt_tokens": fake.random_int(min=0, max=100), "total_tokens": fake.random_int(min=0, max=100)})
    results = factory.LazyAttribute(
        lambda self: sorted(
            [
                {"index": idx, "document": {"text": doc, "multi_modal": None}, "relevance_score": score}
                for idx, doc, score in zip(self.indices, self.documents, self.relevance_scores)
            ],
            key=lambda x: x["relevance_score"],
            reverse=True,
        )[: self.top_n]
    )


# Error response factories
class VllmNotFoundResponseFactory(factory.DictFactory):
    _status_code = 404

    # body
    detail = "Not found"
