from typing import Annotated, Any

from openai.types.responses import Response, ResponseUsage
from pydantic import Field, StringConstraints, model_validator

from api.domain import BaseModel
from api.domain.usage.entities import EnvironmentalImpacts, Usage


class CreateResponsesBody(BaseModel):
    input: Annotated[list[dict] | str, Field(description="A list of messages comprising the conversation so far.")]
    instructions: Annotated[str | None, Field(default=None, description="System or developer guidance for input.")]
    model: Annotated[Annotated[str, StringConstraints(min_length=1)], Field(description="ID of the model to use. Call `/v1/models` endpoint to get the list of available models. For now only `text-generation` model type is supported.")]  # fmt: off


class ResponsesUsage(ResponseUsage):
    prompt_tokens: int = 0
    completion_tokens: int = 0
    cost: float = 0.0
    impacts: EnvironmentalImpacts = EnvironmentalImpacts()

    @model_validator(mode="before")
    @classmethod
    def from_usage(cls, data: Any) -> Any:
        if isinstance(data, Usage):
            data = data.model_dump()
        if not isinstance(data, dict) or "prompt_tokens" not in data:
            return data

        return {
            **data,
            "input_tokens": data["prompt_tokens"],
            "output_tokens": data["completion_tokens"],
            # cache_write_tokens and reasoning_tokens are not forwarded by standard Usage
            "input_tokens_details": {"cached_tokens": data["prompt_tokens_details"]["cached_tokens"], "cache_write_tokens": 0},
            "output_tokens_details": {"reasoning_tokens": 0},
        }


class ResponsesResponse(Response):
    usage: Annotated[ResponsesUsage, Field(default_factory=ResponsesUsage, description="Usage information for the request.")]
