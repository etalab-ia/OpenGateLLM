from typing import Annotated, Any, ClassVar

from openai.types.responses import Response, ResponseOutputMessage, ResponseReasoningItem
from pydantic import Field, field_validator

from api.domain import ForwardablePayload
from api.domain.provider.entities import ProviderJsonResponse
from api.domain.usage.entities import Usage


class CreateResponsesBody(ForwardablePayload):
    # Everything the gateway cannot honor on its own: nothing is stored between requests, and only text is served.
    UNSUPPORTED_PARAMETERS: ClassVar[frozenset[str]] = frozenset({"background", "conversation", "previous_response_id", "prompt", "stream", "tools"})

    model: str
    input: list[dict] | str
    instructions: str | None = None

    def get_prompts(self) -> list[str]:
        items = [{"content": self.input}] if isinstance(self.input, str) else self.input
        prompts = [self.instructions] if self.instructions else []
        for item in items:
            content = item.get("content")
            if isinstance(content, str):
                prompts.append(content)
            elif isinstance(content, list):
                prompts.extend(part["text"] for part in content if isinstance(part, dict) and isinstance(part.get("text"), str))

        return prompts

    def get_unsupported_parameters(self) -> list[str]:
        """The parameters asking for something unsupported; `stream=false`, `tools=[]` or `null` ask for nothing."""
        return sorted(
            name for name, value in (self.model_extra or {}).items() if name in self.UNSUPPORTED_PARAMETERS and value not in (None, False, [])
        )


class Response(Response, ProviderJsonResponse):
    id: Annotated[str, Field(default=None, description="A unique identifier for the /v1/responses response")]
    usage: Annotated[Usage, Field(default_factory=Usage, description="Usage information for the request.")]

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

    def get_completions(self) -> list[str]:
        completions = []
        for item in self.output:
            match item:
                case ResponseOutputMessage(content=parts):
                    completions.extend(part.text if part.type == "output_text" else part.refusal for part in parts)
                case ResponseReasoningItem(content=parts) if parts:
                    completions.extend(part.text for part in parts)

        return completions
