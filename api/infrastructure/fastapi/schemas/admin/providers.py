from typing import Annotated, Literal

from pydantic import BeforeValidator, Field, StringConstraints, field_validator

from api.domain import BaseModel
from api.domain.provider.entities import HostingZone, ProviderType, QosLimit
from api.infrastructure.configuration import ModelProvider
from api.infrastructure.fastapi.schemas import UnixTimestamp


def _max_concurrent_requests(qos_limit: QosLimit) -> int | None:
    return qos_limit.max_concurrent_requests


class CreateRouterProviderBody(ModelProvider):
    pass


class CreateProviderBody(ModelProvider):
    router_id: Annotated[int, Field(..., description="ID of the model to create the provider for (router ID, eg. 123).")]


class CreateProviderResponse(BaseModel):
    id: Annotated[int, Field(..., description="Provider ID.")]
    router_id: Annotated[int, Field(..., description="ID of the router that owns the provider.")]
    user_id: Annotated[int, Field(..., description="ID of the user that owns the provider.")]
    type: Annotated[ProviderType, Field(..., description="Provider type.")]
    url: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1, to_lower=True), Field(default=None, description="Provider API url. The url must only contain the domain name (without `/v1` suffix for example).")]  # fmt: off
    key: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1), Field(default=None, description="Provider API key.")]  # fmt: off
    timeout: Annotated[int, Field(..., ge=1, le=3600, description="Timeout for the provider requests, after user receive an 500 error (model is too busy).")]  # fmt: off
    qos_limit: Annotated[Annotated[int, Field(ge=0)] | None, BeforeValidator(_max_concurrent_requests), Field(default=None, description="Maximum concurrent load for this provider. If omitted, admission is unlimited.")]  # fmt: off
    model_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), Field(..., description="Model name from the model provider.")]  # fmt: off
    model_hosting_zone: Annotated[HostingZone, Field(default=HostingZone.WOR, description="Model hosting zone using ISO 3166-1 alpha-3 code format (e.g., `WOR` for World, `FRA` for France, `USA` for United States). This determines the electricity mix used for carbon intensity calculations. For more information, see https://ecologits.ai", examples=["WOR"])]  # fmt: off
    model_total_params: Annotated[int, Field(default=0, ge=0, description="Total params of the model in billions of parameters for carbon footprint computation. If not provided, the active params will be used if provided, else carbon footprint will not be computed. For more information, see https://ecologits.ai")]  # fmt: off
    model_active_params: Annotated[int, Field(default=0, ge=0, description="Active params of the model in billions of parameters for carbon footprint computation. If not provided, the total params will be used if provided, else carbon footprint will not be computed. For more information, see https://ecologits.ai")]  # fmt: off
    created: Annotated[UnixTimestamp | None, Field(default=None, description="Time of creation, as Unix timestamp.")]  # fmt: off
    updated: Annotated[UnixTimestamp | None, Field(default=None, description="Time of last update, as Unix timestamp.")]  # fmt: off


class UpdateRouterProviderBody(BaseModel):
    timeout: Annotated[int, Field(..., ge=1, le=3600, description="Timeout for the model provider requests, after user receive an 500 error (model is too busy).")]  # fmt: off
    model_hosting_zone: Annotated[HostingZone, Field(..., description="Model hosting zone using ISO 3166-1 alpha-3 code format (e.g., `WOR` for World, `FRA` for France, `USA` for United States). This determines the electricity mix used for carbon intensity calculations. For more information, see https://ecologits.ai")]  # fmt: off
    model_total_params: Annotated[int, Field(..., ge=0, description="Total params of the model in billions of parameters for carbon footprint computation. If 0, the active params will be used if provided, else carbon footprint will not be computed. For more information, see https://ecologits.ai")]  # fmt: off
    model_active_params: Annotated[int, Field(..., ge=0, description="Active params of the model in billions of parameters for carbon footprint computation. If 0, the total params will be used if provided, else carbon footprint will not be computed. For more information, see https://ecologits.ai")]  # fmt: off
    qos_limit: Annotated[int | None, Field(..., ge=0, description="Maximum concurrent load for this provider. Null disables the limit.")]  # fmt: off
    key: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1), Field(default=None, description="Provider API key, never returned. Omit it to keep the stored key, send null to remove it, or a value to replace it: the provider is then probed again with the new key.")]  # fmt: off


class UpdateRouterProvidersItem(UpdateRouterProviderBody):
    id: Annotated[int, Field(..., description="The ID of the provider to update, a provider of the router.")]  # fmt: off


class UpdateRouterProvidersBody(BaseModel):
    providers: Annotated[list[UpdateRouterProvidersItem], Field(..., min_length=1, description="The providers to update, each one given once. The providers of the router left out are not changed.")]  # fmt: off

    @field_validator("providers", mode="after")
    @classmethod
    def each_provider_once(cls, providers: list[UpdateRouterProvidersItem]) -> list[UpdateRouterProvidersItem]:
        provider_ids = [provider.id for provider in providers]
        if len(provider_ids) != len(set(provider_ids)):
            raise ValueError("Each provider must be given once.")
        return providers


class UpdateProviderBody(BaseModel):
    router_id: Annotated[int, Field(..., description="The ID of the router to assign to the provider.")]  # fmt: off
    timeout: Annotated[int, Field(..., ge=1, le=3600, description="Timeout for the model provider requests, after user receive an 500 error (model is too busy).")]  # fmt: off
    model_hosting_zone: Annotated[HostingZone, Field(..., description="Model hosting zone using ISO 3166-1 alpha-3 code format (e.g., `WOR` for World, `FRA` for France, `USA` for United States). This determines the electricity mix used for carbon intensity calculations. For more information, see https://ecologits.ai")]  # fmt: off
    model_total_params: Annotated[int, Field(..., ge=0, description="Total params of the model in billions of parameters for carbon footprint computation. If 0, the active params will be used if provided, else carbon footprint will not be computed. For more information, see https://ecologits.ai")]  # fmt: off
    model_active_params: Annotated[int, Field(..., ge=0, description="Active params of the model in billions of parameters for carbon footprint computation. If 0, the total params will be used if provided, else carbon footprint will not be computed. For more information, see https://ecologits.ai")]  # fmt: off
    qos_limit: Annotated[int | None, Field(..., ge=0, description="Maximum concurrent load for this provider. Null disables the limit.")]  # fmt: off


class ProviderResponse(BaseModel):
    object: Annotated[Literal["provider"], Field(default="provider", description="Type of the object.")]
    id: Annotated[int, Field(description="provider ID.")]  # fmt: off
    router_id: Annotated[int, Field(description="ID of the router that owns the provider.")]  # fmt: off
    user_id: Annotated[int, Field(description="ID of the user that owns the provider.")]  # fmt: off
    provider_type: Annotated[ProviderType, Field(alias="type", description="Provider type.")]  # fmt: off
    url: Annotated[str | None, StringConstraints(strip_whitespace=True, min_length=1, to_lower=True), Field(default=None, description="provider API url. The url must only contain the domain name (without `/v1` suffix for example).")]  # fmt: off
    timeout: Annotated[int, Field(description="Timeout for the provider requests, after user receive an 500 error (model is too busy).")]
    qos_limit: Annotated[Annotated[int, Field(ge=0)] | None, BeforeValidator(_max_concurrent_requests), Field(default=None, description="Maximum concurrent load for this provider. Null disables the limit.")]  # fmt: off
    model_name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1), Field(description="Model name from the model provider.")]
    model_hosting_zone: Annotated[HostingZone, Field(default=HostingZone.WOR, description="Model hosting zone using ISO 3166-1 alpha-3 code format (e.g., `WOR` for World, `FRA` for France, `USA` for United States). This determines the electricity mix used for carbon intensity calculations. For more information, see https://ecologits.ai", examples=["WOR"])]  # fmt: off
    model_total_params: Annotated[int, Field(default=0, ge=0, description="Total params of the model in billions of parameters for carbon footprint computation. If not provided, the active params will be used if provided, else carbon footprint will not be computed. For more information, see https://ecologits.ai")]  # fmt: off
    model_active_params: Annotated[int, Field(default=0, ge=0, description="Active params of the model in billions of parameters for carbon footprint computation. If not provided, the total params will be used if provided, else carbon footprint will not be computed. For more information, see https://ecologits.ai")]  # fmt: off
    max_context_length: Annotated[int | None, Field(default=None, description="Maximum amount of tokens a context could contains, probed on the provider API. It is the same for all the providers of a router.")]  # fmt: off
    vector_size: Annotated[int | None, Field(default=None, description="Dimension of the vectors, probed on the provider API for embeddings models only. It is the same for all the providers of a router.")]  # fmt: off
    created: Annotated[UnixTimestamp | None, Field(default=None, description="Time of creation, as Unix timestamp.")]
    updated: Annotated[UnixTimestamp | None, Field(default=None, description="Time of last update, as Unix timestamp.")]


class ProvidersResponse(BaseModel):
    object: Annotated[Literal["list"], Field(default="list", description="Type of the object.")]
    total: Annotated[int, Field(description="Total number of providers.")]
    offset: Annotated[int, Field(description="Offset of the providers list.")]
    limit: Annotated[int, Field(description="Limit of the providers list.")]
    data: Annotated[list[ProviderResponse], Field(description="List of providers.")]
