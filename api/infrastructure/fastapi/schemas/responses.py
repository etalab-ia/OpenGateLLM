from typing import Annotated, Any

from openai.types.responses import Response, ResponseUsage
from pydantic import Field, StringConstraints, field_validator, model_validator

from api.domain import BaseModel
from api.domain.response.entities import Response as DomainResponse
from api.domain.usage.entities import EnvironmentalImpacts, Usage


class CreateResponsesBody(BaseModel):
    input: Annotated[list[dict] | str, Field(description="The text, or the list of input items, the model responds to.")]
    instructions: Annotated[str | None, Field(default=None, description="System or developer guidance for input.")]
    model: Annotated[Annotated[str, StringConstraints(min_length=1)], Field(description="ID of the model to use. Call `/v1/models` endpoint to get the list of available models. For now only `text-generation` model type is supported.")]  # fmt: off
    stream: Annotated[bool, Field(default=False, description="If set, partial message deltas will be sent. Tokens will be sent as data-only server-sent events as they become available, with the stream terminated by a response.completed message.")]  # fmt: off

    @field_validator("stream", mode="before")
    def validate_stream(cls, stream: bool | None):
        if stream is None:
            return False
        return stream


class ResponsesUsage(ResponseUsage):
    """OpenAI usage (`input_tokens`, `output_tokens`, details), plus the fields of the other endpoints: `prompt_tokens` and `completion_tokens`, `cost` and `impacts`. The provider's details (`cache_write_tokens`, `reasoning_tokens`, ...) are forwarded; they are 0 only when the provider reported none."""

    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0
    impacts: EnvironmentalImpacts = EnvironmentalImpacts()

    @model_validator(mode="before")
    @classmethod
    def from_usage(cls, data: Any) -> Any:
        if isinstance(data, dict) and "prompt_tokens" in data:
            data = Usage.model_validate(data)
        if not isinstance(data, Usage):
            return data

        return DomainResponse.build_openai_usage(data)


class ResponsesResponse(Response):
    usage: Annotated[ResponsesUsage, Field(default_factory=ResponsesUsage, description="Usage information for the request.")]
