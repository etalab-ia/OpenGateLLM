from collections.abc import Iterator
from enum import StrEnum
import random
from typing import Annotated
from uuid import uuid4

import pycountry
from pydantic import Field, RootModel, model_validator

from api.domain import BaseModel, EntitiesPage, ForwardablePayload, RouterType, UtcDatetime
from api.domain.usage.entities import Usage


class ProviderEndpoint(StrEnum):
    AUDIO_TRANSCRIPTIONS = "/audio/transcriptions"
    CHAT_COMPLETIONS = "/chat/completions"
    EMBEDDINGS = "/embeddings"
    MODELS = "/models"
    OCR = "/ocr"
    RERANK = "/rerank"


class Tokenizer(StrEnum):
    """Built-in tokenizers a provider can use instead of a Hugging Face Hub name."""

    TIKTOKEN_GPT2 = "tiktoken_gpt2"
    TIKTOKEN_R50K_BASE = "tiktoken_r50k_base"
    TIKTOKEN_P50K_BASE = "tiktoken_p50k_base"
    TIKTOKEN_P50K_EDIT = "tiktoken_p50k_edit"
    TIKTOKEN_CL100K_BASE = "tiktoken_cl100k_base"
    TIKTOKEN_O200K_BASE = "tiktoken_o200k_base"


# Add world as a country code, default value of the carbon footprint computation framework
_country_codes = [country.alpha_3 for country in pycountry.countries] + ["WOR"]
HostingZone = StrEnum("HostingZone", {str(code).upper(): str(code) for code in sorted(set(_country_codes))})


class ProviderJsonResponse(BaseModel):
    def get_completions(self) -> list[str]:
        return []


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


ProviderPage = EntitiesPage["Provider"]


class Provider(BaseModel):
    id: int
    router_id: int
    user_id: int
    type: ProviderType
    url: str
    key: Annotated[str | None, Field(default=None, repr=False)]
    timeout: int
    model_name: str
    tokenizer_name: str
    hf_token: Annotated[str | None, Field(default=None, repr=False)]
    model_hosting_zone: HostingZone = HostingZone.WOR
    model_total_params: int = 0
    model_active_params: int = 0
    max_context_length: int | None = None
    vector_size: int | None = None
    created: UtcDatetime
    updated: UtcDatetime
    qos_limit: int | None = None

    def with_router_id(self, router_id: int) -> "Provider":
        return self.model_copy(update={"router_id": router_id})

    def with_timeout(self, timeout: int) -> "Provider":
        return self.model_copy(update={"timeout": timeout})

    def with_tokenizer_name(self, tokenizer_name: str) -> "Provider":
        return self.model_copy(update={"tokenizer_name": tokenizer_name})

    def with_hf_token(self, hf_token: str | None) -> "Provider":
        return self.model_copy(update={"hf_token": hf_token})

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

    def with_qos_limit(self, qos_limit: int | None) -> "Provider":
        return self.model_copy(update={"qos_limit": qos_limit})

    @property
    def is_closed(self) -> bool:
        return self.qos_limit == 0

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

    def without_provider(self, provider_id: int) -> "Providers":
        return Providers([provider for provider in self.root if provider.id != provider_id])

    @property
    def open_providers(self) -> list[Provider]:
        return [provider for provider in self.root if not provider.is_closed]

    @property
    def are_ranked_by_load_rate(self) -> bool:
        open_providers = self.open_providers
        return len(open_providers) > 0 and all(provider.qos_limit is not None for provider in open_providers)

    @property
    def capabilities(self) -> "ProviderCapabilities | None":
        return self.root[0].capabilities if self.root else None

    def are_compatible_with_vector_size(self, vector_size: int | None) -> bool:
        return self.capabilities is None or self.capabilities.vector_size == vector_size

    def are_compatible_with_max_context_length(self, max_context_length: int | None) -> bool:
        return self.capabilities is None or self.capabilities.max_context_length == max_context_length

    def are_compatible_with_qos_limit(self, qos_limit: int | None) -> bool:
        if qos_limit == 0:
            return True
        return all((provider.qos_limit is None) == (qos_limit is None) for provider in self.open_providers)


class ProviderLoads(BaseModel):
    load_by_provider_id: dict[int, int]

    def load_of(self, provider: Provider) -> int:
        return self.load_by_provider_id[provider.id]

    def sort_by_load_rate(self, providers: list[Provider], random_generator: random.Random) -> list[Provider]:
        return sorted(providers, key=lambda provider: self._load_rate_sort_key(provider, random_generator))

    def _load_rate_sort_key(self, provider: Provider, random_generator: random.Random) -> tuple[float, int, float]:
        load = self.load_by_provider_id[provider.id]
        free_slots = provider.qos_limit - load
        return load / provider.qos_limit, -free_slots, random_generator.random()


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

    def get_usage(self) -> Usage | None:
        if self.data is None or "usage" not in self.data.model_fields_set:
            return None

        return self.data.usage

    def with_usage(self, usage: Usage) -> "ProviderResponse":
        if self.data is None:
            return self

        return self.model_copy(update={"data": self.data.model_copy(update={"usage": usage})})
