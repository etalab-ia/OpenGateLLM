from typing import Annotated, Any

from openai.types.responses import Response, ResponseFunctionToolCall, ResponseOutputMessage, ResponseReasoningItem
from pydantic import Field, field_validator, model_validator

from api.domain import ForwardablePayload
from api.domain.provider.entities import ProviderJsonResponse
from api.domain.usage.entities import Usage


class CreateResponsesBody(ForwardablePayload):
    model: str
    input: list[dict] | str
    instructions: str | None = None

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
        """The providers answer with the OpenAI Responses usage; the gateway handles tokens the way the other capabilities do."""
        if not isinstance(value, dict) or "input_tokens" not in value:
            return value

        return {
            "prompt_tokens": value["input_tokens"],
            "completion_tokens": value["output_tokens"],
            "total_tokens": value.get("total_tokens", value["input_tokens"] + value["output_tokens"]),
            "prompt_tokens_details": value.get("input_tokens_details"),
        }

    @staticmethod
    def build_openai_usage(usage: Usage) -> dict:
        """The OpenAI names clients read, next to the gateway's tokens, cost and impacts. Providers do not report cache writes and reasoning to the gateway: they are 0."""
        return {
            **usage.model_dump(),
            "input_tokens": usage.prompt_tokens,
            "output_tokens": usage.completion_tokens,
            "input_tokens_details": {"cached_tokens": usage.prompt_tokens_details.cached_tokens, "cache_write_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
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
