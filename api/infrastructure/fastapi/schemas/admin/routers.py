from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, StringConstraints

from api.domain import BaseModel
from api.domain.provider.entities import Providers
from api.domain.router.entities import RouterType
from api.infrastructure.fastapi.schemas import UnixTimestamp


class CreateRouterBody(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), Field(description="Name of the model router.", examples=["model-router-1"])]  # fmt: off
    router_type: Annotated[RouterType, Field(alias="type", description="Type of the model router. It will be used to identify the model router type.", examples=["text-generation"])]  # fmt: off
    aliases: Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]], Field(default_factory=list, description="Aliases of the model. It will be used to identify the model by users.", examples=[["model-alias", "model-alias-2"]])]  # fmt: off
    cost_prompt_tokens: Annotated[float, Field(default=0.0, ge=0.0, description="Cost of a million prompt tokens")]
    cost_completion_tokens: Annotated[float, Field(default=0.0, ge=0.0, description="Cost of a million completion tokens")]
    qos_retries_before_reject: Annotated[int | None, Field(default=None, ge=0, description="Number of admission retries before rejecting a saturated request. Null disables the admission limit.")]  # fmt: off
    vector_size: Annotated[int | None, Field(default=None, ge=1, description="Dimension of the vectors of the model, for embeddings models only. Every provider of the router must return vectors of this size. It cannot be changed afterwards. If omitted, it is taken from the first provider added to the router.")]  # fmt: off
    max_context_length: Annotated[int | None, Field(default=None, ge=1, description="Maximum amount of tokens a context can contain. Every provider of the router must report this value. It cannot be changed afterwards. If omitted, it is taken from the first provider added to the router.")]  # fmt: off


class UpdateRouterBody(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), Field(..., description="Name of the model router.", examples=["model-router-1"])]  # fmt: off
    router_type: Annotated[RouterType, Field(..., description="Type of the model router. It will be used to identify the model router type.", examples=["text-generation"], alias="type")]  # fmt: off
    aliases: Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]], Field(..., description="Aliases of the model replacing the current ones. It will be used to identify the model by users. An empty list removes all the aliases.", examples=[["model-alias", "model-alias-2"]])]  # fmt: off
    cost_prompt_tokens: Annotated[float, Field(..., ge=0.0, description="Cost of a million prompt tokens")]
    cost_completion_tokens: Annotated[float, Field(..., ge=0.0, description="Cost of a million completion tokens")]  # fmt: off
    qos_retries_before_reject: Annotated[int | None, Field(..., ge=0, description="Number of admission retries before rejecting a saturated request. Null disables the admission limit.")]  # fmt: off


def _count_providers(value: object) -> object:
    return len(value) if isinstance(value, Providers) else value


class RouterResponse(BaseModel):
    object: Annotated[Literal["router"], Field(default="router", description="Type of the object.")]
    id: Annotated[int, Field(description="ID of the router.")]
    name: Annotated[str, Field(description="Name of the router.")]
    user_id: Annotated[int, Field(description="ID of the user that owns the router.")]
    router_type: Annotated[RouterType, Field(alias="type", description="Type of the model router. It will be used to identify the model router type.", examples=["text-generation"])]  # fmt: off
    aliases: Annotated[list[Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=64)]], Field(description="Aliases of the model. It will be used to identify the model by users.", examples=[["model-alias", "model-alias-2"]])]  # fmt: off
    cost_prompt_tokens: Annotated[float, Field(description="Cost of a million prompt tokens")]
    cost_completion_tokens: Annotated[float, Field(description="Cost of a million completion tokens")]
    qos_retries_before_reject: Annotated[int | None, Field(default=None, ge=0, description="Number of admission retries before rejecting a saturated request. Null disables the admission limit.")]  # fmt: off
    vector_size: Annotated[int | None, Field(default=None, description="Dimension of the vectors of the model, for embeddings models only. Every provider of the router returns vectors of this size.")]  # fmt: off
    max_context_length: Annotated[int | None, Field(default=None, description="Maximum amount of tokens a context can contain. Null when unknown.")]  # fmt: off
    providers: Annotated[int, BeforeValidator(_count_providers), Field(default=0, description="Number of providers in the router.")]
    created: Annotated[UnixTimestamp, Field(description="Time of creation, as Unix timestamp.")]
    updated: Annotated[UnixTimestamp, Field(description="Time of last update, as Unix timestamp.")]


class RoutersResponse(BaseModel):
    object: Annotated[Literal["list"], Field(default="list", description="Type of the object.")]
    total: Annotated[int, Field(description="Total number of routers.")]
    offset: Annotated[int, Field(description="Offset of the routers list.")]
    limit: Annotated[int, Field(description="Limit of the routers list.")]
    data: Annotated[list[RouterResponse], Field(description="List of routers.")]
