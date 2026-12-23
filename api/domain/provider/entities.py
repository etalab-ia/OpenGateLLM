from collections.abc import Iterator
from enum import StrEnum
import random
from typing import Annotated
from uuid import uuid4

import pycountry
from pydantic import ConfigDict, Field, RootModel, model_validator

from api.domain import BaseModel, EntitiesPage, ForwardablePayload, RouterType, UtcDatetime
from api.domain.usage.entities import Usage


class ProviderEndpoint(StrEnum):
    AUDIO_TRANSCRIPTIONS = "/audio/transcriptions"
    CHAT_COMPLETIONS = "/chat/completions"
    EMBEDDINGS = "/embeddings"
    MODELS = "/models"
    OCR = "/ocr"
    RERANK = "/rerank"
    RESPONSES = "/responses"


# Add world as a country code, default value of the carbon footprint computation framework
_country_codes = [country.alpha_3 for country in pycountry.countries] + ["WOR"]
HostingZone = StrEnum("HostingZone", {str(code).upper(): str(code) for code in sorted(set(_country_codes))})


class ProviderJsonResponse(BaseModel):
    def get_error(self) -> str | None:
        """An error the provider reported inside a well-formed response."""
        return None

    def get_completions(self) -> list[str]:
        return []

    def with_usage(self, usage: Usage) -> "ProviderJsonResponse":
        return self.model_copy(update={"usage": usage})


class ProviderModel(BaseModel):
    id: str
    type: RouterType
    aliases: list[str] = []
    created: int
    owned_by: str
    max_context_length: int | None = None


class ProviderModels(ProviderJsonResponse):
    data: list[ProviderModel]


class ProviderType(StrEnum):
    ALBERT = "albert"
    OPENAI = "openai"
    MISTRAL = "mistral"
    TEI = "tei"
    VLLM = "vllm"
    EDENAI = "edenai"

    def is_compatible_with(self, router_type: RouterType) -> bool:
        return self.value in COMPATIBLE_PROVIDER_TYPES[router_type]


COMPATIBLE_PROVIDER_TYPES: dict[RouterType, list[str]] = {
    RouterType.AUTOMATIC_SPEECH_RECOGNITION: [  # audio transcriptions
        ProviderType.ALBERT.value,
        ProviderType.MISTRAL.value,
        ProviderType.OPENAI.value,
        ProviderType.VLLM.value,
    ],
    RouterType.TEXT_EMBEDDINGS_INFERENCE: [  # embeddings
        ProviderType.ALBERT.value,
        ProviderType.OPENAI.value,
        ProviderType.MISTRAL.value,
        ProviderType.TEI.value,
        ProviderType.VLLM.value,
    ],
    RouterType.TEXT_GENERATION: [  # chat completions
        ProviderType.ALBERT.value,
        ProviderType.EDENAI.value,
        ProviderType.MISTRAL.value,
        ProviderType.OPENAI.value,
        ProviderType.VLLM.value,
    ],
    RouterType.TEXT_CLASSIFICATION: [  # rerank
        ProviderType.ALBERT.value,
        ProviderType.TEI.value,
        ProviderType.VLLM.value,
    ],
    RouterType.IMAGE_TO_TEXT: [  # ocr
        ProviderType.MISTRAL.value,
    ],
}


class ProviderSortField(StrEnum):
    ID = "id"
    MODEL_NAME = "model_name"
    CREATED = "created"


class ProviderUpdateRejectionField(StrEnum):
    ID = "id"
    QOS_LIMIT = "qos_limit"
    KEY = "key"


ProviderPage = EntitiesPage["Provider"]


class QosLimit(RootModel[Annotated[int | None, Field(ge=0)]]):
    """How many concurrent requests a provider takes: unlimited (None), closed (0), or at most that number."""

    model_config = ConfigDict(frozen=True)

    @property
    def max_concurrent_requests(self) -> int | None:
        return self.root

    @property
    def is_unlimited(self) -> bool:
        return self.root is None

    @property
    def is_closed(self) -> bool:
        return self.root == 0

    def has_same_mode_as(self, other: "QosLimit") -> bool:
        """Both unlimited, or both limited: the providers of a router must all be in the same mode."""
        return self.is_unlimited == other.is_unlimited


class KeyChange(BaseModel):
    model_config = ConfigDict(frozen=True)

    is_unchanged: bool
    new_key: Annotated[str | None, Field(default=None, repr=False)]

    @model_validator(mode="after")
    def _no_new_key_when_unchanged(self) -> "KeyChange":
        if self.is_unchanged and self.new_key is not None:
            raise ValueError("An unchanged key cannot carry a new key.")
        return self

    @classmethod
    def unchanged(cls) -> "KeyChange":
        return cls(is_unchanged=True)

    @classmethod
    def replaced_by(cls, new_key: str) -> "KeyChange":
        return cls(is_unchanged=False, new_key=new_key)

    @classmethod
    def removed(cls) -> "KeyChange":
        return cls(is_unchanged=False, new_key=None)

    def resulting_key(self, stored_key: str | None) -> str | None:
        return stored_key if self.is_unchanged else self.new_key


class Provider(BaseModel):
    id: int
    router_id: int
    user_id: int
    type: ProviderType
    url: str
    key: Annotated[str | None, Field(default=None, repr=False)]
    timeout: int
    model_name: str
    model_hosting_zone: HostingZone = HostingZone.WOR
    model_total_params: int = 0
    model_active_params: int = 0
    max_context_length: int | None = None
    vector_size: int | None = None
    created: UtcDatetime
    updated: UtcDatetime
    qos_limit: QosLimit = QosLimit(None)

    def with_router_id(self, router_id: int) -> "Provider":
        return self.model_copy(update={"router_id": router_id})

    def with_key(self, key: str | None) -> "Provider":
        return self.model_copy(update={"key": key})

    def with_timeout(self, timeout: int) -> "Provider":
        return self.model_copy(update={"timeout": timeout})

    def with_model_hosting_zone(self, model_hosting_zone: HostingZone) -> "Provider":
        return self.model_copy(update={"model_hosting_zone": model_hosting_zone})

    def with_model_total_params(self, model_total_params: int) -> "Provider":
        return self.model_copy(update={"model_total_params": model_total_params})

    def with_model_active_params(self, model_active_params: int) -> "Provider":
        return self.model_copy(update={"model_active_params": model_active_params})

    def with_max_context_length(self, max_context_length: int | None) -> "Provider":
        return self.model_copy(update={"max_context_length": max_context_length})

    def with_vector_size(self, vector_size: int | None) -> "Provider":
        return self.model_copy(update={"vector_size": vector_size})

    def with_qos_limit(self, qos_limit: QosLimit) -> "Provider":
        return self.model_copy(update={"qos_limit": qos_limit})

    def belongs_to(self, router_id: int | None) -> bool:
        return router_id is None or self.router_id == router_id

    @property
    def is_closed(self) -> bool:
        return self.qos_limit.is_closed

    @property
    def capabilities(self) -> "ProviderCapabilities":
        return ProviderCapabilities(max_context_length=self.max_context_length, vector_size=self.vector_size)


class Providers(RootModel[list[Provider]]):
    def __iter__(self) -> Iterator[Provider]:
        return iter(self.root)

    def __len__(self) -> int:
        return len(self.root)

    def with_provider(self, provider: Provider) -> "Providers":
        return Providers([*self.root, provider])

    def has_provider(self, provider_id: int) -> bool:
        return any(provider.id == provider_id for provider in self.root)

    def get_provider(self, provider_id: int) -> Provider | None:
        return next((provider for provider in self.root if provider.id == provider_id), None)

    def whose_key_changes_in(self, updated_providers: list[Provider]) -> list[Provider]:
        stored_keys = {provider.id: provider.key for provider in self.root}
        return [provider for provider in updated_providers if provider.key != stored_keys.get(provider.id)]

    def whose_qos_limit_changes_in(self, updated_providers: list[Provider]) -> list[Provider]:
        stored_qos_limits = {provider.id: provider.qos_limit for provider in self.root}
        return [provider for provider in updated_providers if provider.qos_limit != stored_qos_limits.get(provider.id)]

    def with_updated_providers(self, updated_providers: list[Provider]) -> "Providers":
        updated_by_id = {provider.id: provider for provider in updated_providers}
        return Providers([updated_by_id.get(provider.id, provider) for provider in self.root])

    def without_provider(self, provider_id: int) -> "Providers":
        return Providers([provider for provider in self.root if provider.id != provider_id])

    @property
    def open_providers(self) -> list[Provider]:
        return [provider for provider in self.root if not provider.is_closed]

    @property
    def limited_open_providers(self) -> list[Provider]:
        return [provider for provider in self.open_providers if provider.qos_limit.max_concurrent_requests is not None]

    @property
    def are_ranked_by_load_rate(self) -> bool:
        open_providers = self.open_providers
        return len(open_providers) > 0 and all(not provider.qos_limit.is_unlimited for provider in open_providers)

    @property
    def capabilities(self) -> "ProviderCapabilities | None":
        return self.root[0].capabilities if self.root else None

    def are_compatible_with_qos_limit(self, qos_limit: QosLimit) -> bool:
        if qos_limit.is_closed:
            return True
        return all(provider.qos_limit.has_same_mode_as(qos_limit) for provider in self.open_providers)


class ProviderLoads(BaseModel):
    load_by_provider_id: dict[int, int]

    def load_of(self, provider: Provider) -> int:
        return self.load_by_provider_id[provider.id]

    def sort_by_load_rate(self, providers: list[Provider], random_generator: random.Random) -> list[Provider]:
        return sorted(providers, key=lambda provider: self._load_rate_sort_key(provider, random_generator))

    def _load_rate_sort_key(self, provider: Provider, random_generator: random.Random) -> tuple[float, int, float]:
        load = self.load_by_provider_id[provider.id]
        limit = provider.qos_limit.max_concurrent_requests
        free_slots = limit - load
        return load / limit, -free_slots, random_generator.random()


class ProviderCapabilities(BaseModel):
    max_context_length: int | None
    vector_size: int | None = None


class ProviderRequest(BaseModel):
    id: Annotated[str, Field(default_factory=lambda: uuid4().hex, description="The request identifier.")]
    endpoint: Annotated[ProviderEndpoint, Field(description="The capability targeted by the request.")]
    payload: Annotated[ForwardablePayload | None, Field(default=None, description="The payload to use for the request.")]


class ProviderChunkResponse(BaseModel):
    content: Annotated[str, Field(description="One raw server-sent-event line as emitted by the provider.")]
    status_code: Annotated[int, Field(description="The HTTP status code of the streamed response.")]


class ProviderResponse(BaseModel):
    data: Annotated[ProviderJsonResponse | None, Field(default=None, description="The JSON data to use for the response.")]
    text: Annotated[str | None, Field(default=None, description="The text data to use for the response.")]

    @model_validator(mode="after")
    def validate_data_and_text(self) -> "ProviderResponse":
        if self.data is not None and self.text is not None:
            raise ValueError("data and text cannot be set at the same time")

        if self.data is None and self.text is None:
            raise ValueError("data and text cannot be None at the same time")

        return self

    def get_completions(self) -> list[str]:
        if self.data is not None:
            return self.data.get_completions()
        else:
            return [self.text.strip()]

    def get_error(self) -> str | None:
        return self.data.get_error() if self.data is not None else None

    def get_usage(self) -> Usage | None:
        if self.data is None or "usage" not in self.data.model_fields_set:
            return None

        return self.data.usage

    def with_usage(self, usage: Usage) -> "ProviderResponse":
        if self.data is None:
            return self

        return self.model_copy(update={"data": self.data.with_usage(usage)})
