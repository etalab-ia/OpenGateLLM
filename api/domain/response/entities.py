from datetime import UTC, datetime
import json
from json import JSONDecodeError
from typing import Annotated, Any

from openai.types.responses import Response, ResponseFunctionToolCall, ResponseOutputMessage, ResponseReasoningItem
from pydantic import Field, field_validator, model_validator

from api.domain import BaseModel, ForwardablePayload, UtcDatetime
from api.domain.provider.entities import ProviderJsonResponse
from api.domain.usage.entities import Usage


class CreateResponsesBody(ForwardablePayload):
    model: str
    input: list[dict] | str
    instructions: str | None = None
    stream: bool = False

    def get_prompts(self) -> list[str]:
        items = [{"content": self.input}] if isinstance(self.input, str) else self.input
        prompts = [self.instructions] if self.instructions else []
        for item in items:
            # a message has a `content`, the result of a tool call an `output`
            for content in (item.get("content"), item.get("output")):
                if isinstance(content, str):
                    prompts.append(content)
                elif isinstance(content, list):
                    prompts.extend(part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str))

        return prompts


class Response(Response, ProviderJsonResponse):
    id: Annotated[str, Field(default=None, description="A unique identifier for the /v1/responses response")]
    usage: Annotated[Usage, Field(default_factory=Usage, description="Usage information for the request.")]

    @model_validator(mode="before")
    @classmethod
    def drop_missing_usage(cls, data: Any) -> Any:
        """A null or partial usage (a failed response has one) counts as not sent: the gateway bills its own estimate."""
        if isinstance(data, dict) and "usage" in data and cls.is_usage_missing(data["usage"]):
            return {key: value for key, value in data.items() if key != "usage"}

        return data

    @staticmethod
    def is_usage_missing(usage: Any) -> bool:
        if not isinstance(usage, dict):
            return usage is None
        if "input_tokens" not in usage and "output_tokens" not in usage:
            return not usage

        return usage.get("input_tokens") is None or usage.get("output_tokens") is None

    @field_validator("usage", mode="before")
    @classmethod
    def usage_from_provider(cls, value: Any) -> Any:
        """The providers answer with the OpenAI Responses usage; the gateway keeps every provider detail next to the token names it computes."""
        if not isinstance(value, dict) or "input_tokens" not in value:
            return value

        return {
            **value,
            "prompt_tokens": value["input_tokens"],
            "completion_tokens": value["output_tokens"],
            "total_tokens": value.get("total_tokens", value["input_tokens"] + value["output_tokens"]),
            "prompt_tokens_details": value.get("input_tokens_details"),
        }

    def with_usage(self, usage: Usage) -> "Response":
        """The billed gateway usage, keeping every usage detail the provider reported."""
        return self.model_copy(update={"usage": usage.model_copy(update=self.usage.model_extra)})

    @staticmethod
    def build_openai_usage(usage: Usage) -> dict:
        """The OpenAI names clients read, next to the gateway's tokens, cost and impacts. The provider's detail (cache write, reasoning) is forwarded; a provider that reported none gets the neutral defaults."""
        extras = usage.model_extra
        return {
            **usage.model_dump(),
            "input_tokens": extras.get("input_tokens") or usage.prompt_tokens,
            "output_tokens": extras.get("output_tokens", usage.completion_tokens),
            "input_tokens_details": {
                "cached_tokens": usage.prompt_tokens_details.cached_tokens,
                "cache_write_tokens": 0,
                **(extras.get("input_tokens_details") or {}),
            },
            "output_tokens_details": extras.get("output_tokens_details") or {"reasoning_tokens": 0},
        }

    def get_completions(self) -> list[str]:
        completions = []
        for item in self.output:
            match item:
                case ResponseOutputMessage(content=parts):
                    completions.extend(part.text if part.type == "output_text" else part.refusal for part in parts)
                case ResponseReasoningItem(content=parts) if parts:
                    completions.extend(part.text for part in parts)
                case ResponseFunctionToolCall(arguments=arguments):
                    completions.append(arguments)

        return completions

    def get_error(self) -> str | None:
        if self.status != "failed":
            return None

        return ResponsesChunk.describe_error(event_type="response.failed", error=self.error.model_dump() if self.error else {})


# Every one of these ends the stream and carries the final `response` object.
_TERMINAL_EVENT_TYPES = {"response.completed", "response.incomplete", "response.failed"}


class ResponsesChunk:
    @staticmethod
    def parse_chunk(chunk: str) -> dict | None:
        chunk = chunk.removeprefix("data: ").strip()
        if not chunk:
            return None

        try:
            parsed = json.loads(chunk)
        except JSONDecodeError:
            return None

        return parsed if isinstance(parsed, dict) else None

    @staticmethod
    def build_incomplete_chunk(last_chunk: dict, last_response: dict | None) -> dict:
        """The terminal event of a stream the provider closed without one: the client still needs a valid end."""
        fallback = {
            "object": "response",
            "created_at": int(datetime.now(tz=UTC).timestamp()),
            "output": [],
            "parallel_tool_calls": True,
            "tool_choice": "auto",
            "tools": [],
        }

        return {
            "type": "response.incomplete",
            "sequence_number": ResponsesChunk.get_next_sequence_number(last_chunk=last_chunk),
            "response": {**fallback, **(last_response or {}), "status": "incomplete"},
        }

    @staticmethod
    def build_error_chunk(last_chunk: dict, message: str) -> dict:
        """The event of a stream the gateway could not finish: without a `type`, the OpenAI SDK reads it as another event."""
        return {
            "type": "error",
            "sequence_number": ResponsesChunk.get_next_sequence_number(last_chunk=last_chunk),
            "code": "server_error",
            "message": message,
            "param": None,
        }

    @staticmethod
    def get_next_sequence_number(last_chunk: dict) -> int:
        sequence_number = last_chunk.get("sequence_number")

        return sequence_number + 1 if isinstance(sequence_number, int) else 0

    @staticmethod
    def describe_error(event_type: str, error: dict) -> str:
        """What the provider said of an error, for the trace: the client reads it in the event itself."""
        code = error.get("code")

        return f"{event_type}: {code}" if code else event_type

    @staticmethod
    def build_usage_chunk(terminal_chunk: dict, request_id: str, model: str, usage: Usage) -> dict:
        response = terminal_chunk.get("response") or {}

        return {
            **terminal_chunk,
            "response": {**response, "id": request_id, "model": model, "usage": Response.build_openai_usage(usage)},
        }


class ResponsesStreamReader(BaseModel):
    """Reads a provider's responses stream one SSE line at a time: tells what to relay, and keeps what was delivered.

    An event is an `event:` line followed by a `data:` line whose `type` repeats the event name, so the `event:` line is
    dropped and rebuilt with the data. The terminal event (`completed`, `incomplete`, `failed`) is held back: it carries the
    provider's usage, and the use case sends it again with the usage it billed. A stream closed without one ends on a
    `response.incomplete` built from the last response the provider described. A `response.failed` or an `error` event
    reaches the client as is, with the provider's error: the reader only keeps that error for the trace. An `error` event
    ends the stream too, but it has no response to carry the usage: it is relayed last, unchanged.
    """

    model: str
    request_id: str
    delivered_deltas: list[str] = []
    last_delivered_chunk: dict | None = None
    last_response: dict | None = None
    terminal_chunk: dict | None = None
    provider_usage: Usage | None = None
    provider_error: str | None = None
    first_token_at: UtcDatetime | None = None
    has_reached_stream_end: bool = False

    @property
    def has_delivered_chunks(self) -> bool:
        return self.last_delivered_chunk is not None

    @property
    def delivered_completions(self) -> list[str]:
        """The deltas as one text: the tokenizer separates the texts it is given, which would add a token to almost every delta."""
        return ["".join(self.delivered_deltas)] if self.delivered_deltas else []

    def read(self, line: str) -> str | None:
        """The line to relay, rewritten under the router name, or None when it must not reach the client."""
        if line.startswith("event: "):
            return None
        if not line.startswith("data: "):
            return line

        chunk = ResponsesChunk.parse_chunk(chunk=line)
        event_type = chunk.get("type") if chunk is not None else None
        if chunk is None or not isinstance(event_type, str):
            return line

        # clients read the id and the model of the response, which the provider names its own way
        if isinstance(chunk.get("response"), dict):
            chunk["response"] = {**chunk["response"], "id": self.request_id, "model": self.model}
            self.last_response = chunk["response"]

        self.last_delivered_chunk = chunk
        if event_type == "error":
            self.has_reached_stream_end = True
            self.terminal_chunk = chunk
            self.provider_error = ResponsesChunk.describe_error(event_type=event_type, error=chunk)
            return None

        if event_type in _TERMINAL_EVENT_TYPES:
            self.has_reached_stream_end = True
            self.terminal_chunk = chunk
            response = chunk.get("response") if isinstance(chunk.get("response"), dict) else {}
            if not Response.is_usage_missing(usage := response.get("usage")):
                self.provider_usage = Usage.model_validate(Response.usage_from_provider(usage))
            if event_type == "response.failed":
                error = response.get("error") if isinstance(response.get("error"), dict) else {}
                self.provider_error = ResponsesChunk.describe_error(event_type=event_type, error=error)
            return None

        if isinstance(delta := chunk.get("delta"), str) and delta:
            self.delivered_deltas.append(delta)
            if self.first_token_at is None:
                self.first_token_at = datetime.now(tz=UTC)

        return f"event: {event_type}\ndata: {json.dumps(chunk)}"

    def build_error_content(self, content: str) -> str:
        detail = (ResponsesChunk.parse_chunk(chunk=content) or {}).get("detail")
        message = detail if isinstance(detail, str) else content

        return json.dumps(ResponsesChunk.build_error_chunk(last_chunk=self.last_delivered_chunk or {}, message=message))

    def build_usage_line(self, usage: Usage) -> str:
        if self.terminal_chunk is not None and self.terminal_chunk["type"] == "error":
            return f"event: error\ndata: {json.dumps(self.terminal_chunk)}"

        terminal_chunk = self.terminal_chunk or ResponsesChunk.build_incomplete_chunk(
            last_chunk=self.last_delivered_chunk or {}, last_response=self.last_response
        )
        if self.provider_usage is not None:
            usage = usage.model_copy(update=self.provider_usage.model_extra)
        usage_chunk = ResponsesChunk.build_usage_chunk(terminal_chunk=terminal_chunk, request_id=self.request_id, model=self.model, usage=usage)

        return f"event: {usage_chunk['type']}\ndata: {json.dumps(usage_chunk)}"
