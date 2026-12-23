from datetime import UTC, datetime
import math
from typing import Annotated, ClassVar

from pydantic import BaseModel, ConfigDict, Field, RootModel

from api.domain import EntitiesPage, RouterType, UtcDatetime
from api.domain.model.errors import InconsistentModelMaxContextLengthError, InconsistentModelQosLimitError, InconsistentModelVectorSizeError
from api.domain.plan.entities import LimitType
from api.domain.provider.entities import Provider, ProviderCapabilities, Providers, ProviderType, QosLimit
from api.domain.provider.errors import InvalidProviderTypeError

RouterPage = EntitiesPage["Router"]


class QosMaxWait(RootModel[Annotated[float | None, Field(ge=0)]]):
    model_config = ConfigDict(frozen=True)

    @property
    def seconds(self) -> float | None:
        return self.root

    @property
    def enforces_limits(self) -> bool:
        return self.root is not None

    def deadline_from(self, now: float) -> float:
        return now + (self.root or 0)

    @property
    def shortest_retry_after_seconds(self) -> int:
        return max(1, math.ceil(self.root or 0))


class Router(BaseModel):
    id: int
    name: str
    user_id: int
    type: RouterType
    aliases: list[str]
    cost_prompt_tokens: float
    cost_completion_tokens: float
    providers: Providers
    created: UtcDatetime
    updated: UtcDatetime
    qos_max_wait_seconds: QosMaxWait = QosMaxWait(None)

    def with_name(self, name: str) -> "Router":
        return self.model_copy(update={"name": name})

    def with_type(self, router_type: RouterType) -> "Router":
        return self.model_copy(update={"type": router_type})

    def with_cost_prompt_tokens(self, prompt_tokens: float) -> "Router":
        return self.model_copy(update={"cost_prompt_tokens": prompt_tokens})

    def with_cost_completion_tokens(self, completion_tokens: float) -> "Router":
        return self.model_copy(update={"cost_completion_tokens": completion_tokens})

    def with_aliases(self, aliases: list[str]) -> "Router":
        return self.model_copy(update={"aliases": aliases})

    def with_qos_max_wait_seconds(self, qos_max_wait_seconds: QosMaxWait) -> "Router":
        return self.model_copy(update={"qos_max_wait_seconds": qos_max_wait_seconds})

    def with_provider(self, provider: Provider) -> "Router":
        return self.model_copy(update={"providers": self.providers.with_provider(provider)})

    def with_updated_providers(self, updated_providers: list[Provider]) -> "Router":
        return self.model_copy(update={"providers": self.providers.with_updated_providers(updated_providers)})

    def is_compatible_with_provider_type(self, provider_type: ProviderType) -> bool:
        return provider_type.is_compatible_with(router_type=self.type)

    def check_provider(
        self, provider: Provider
    ) -> InvalidProviderTypeError | InconsistentModelVectorSizeError | InconsistentModelMaxContextLengthError | InconsistentModelQosLimitError | None:
        if self.providers.has_provider(provider.id):
            return self.check_qos_limit(provider)
        if not self.is_compatible_with_provider_type(provider.type):
            return InvalidProviderTypeError(provider_type=provider.type.value, router_type=self.type.value)
        return self.check_provider_to_create(capabilities=provider.capabilities, qos_limit=provider.qos_limit)

    def check_provider_to_create(
        self, capabilities: ProviderCapabilities, qos_limit: QosLimit
    ) -> InconsistentModelVectorSizeError | InconsistentModelMaxContextLengthError | InconsistentModelQosLimitError | None:
        capabilities_error = self.check_capabilities(capabilities)
        if capabilities_error is not None:
            return capabilities_error
        if not self.providers.are_compatible_with_qos_limit(qos_limit):
            return InconsistentModelQosLimitError(router_id=self.id, router_name=self.name)
        return None

    def check_capabilities(
        self, capabilities: ProviderCapabilities
    ) -> InconsistentModelVectorSizeError | InconsistentModelMaxContextLengthError | None:
        if self.has_providers and capabilities.vector_size != self.vector_size:
            return InconsistentModelVectorSizeError(
                actual_vector_size=capabilities.vector_size,
                expected_vector_size=self.vector_size,
                router_name=self.name,
            )
        if self.has_providers and capabilities.max_context_length != self.max_context_length:
            return InconsistentModelMaxContextLengthError(
                actual_max_context_length=capabilities.max_context_length,
                expected_max_context_length=self.max_context_length,
                router_name=self.name,
            )
        return None

    def check_qos_limit(self, provider: Provider) -> InconsistentModelQosLimitError | None:
        other_providers = self.providers.without_provider(provider.id)
        if not other_providers.are_compatible_with_qos_limit(provider.qos_limit):
            return InconsistentModelQosLimitError(router_id=self.id, router_name=self.name)
        return None

    @property
    def has_providers(self) -> bool:
        return len(self.providers) > 0

    @property
    def vector_size(self) -> int | None:
        """The vector size of the first provider, which every other provider must match: None without providers."""
        capabilities = self.providers.capabilities
        return capabilities.vector_size if capabilities is not None else None

    @property
    def max_context_length(self) -> int | None:
        """The max context length of the first provider, which every other provider must match: None without providers."""
        capabilities = self.providers.capabilities
        return capabilities.max_context_length if capabilities is not None else None

    @property
    def open_providers(self) -> list[Provider]:
        return self.providers.open_providers

    @property
    def limited_open_providers(self) -> list[Provider]:
        return self.providers.limited_open_providers

    @property
    def enforces_limits(self) -> bool:
        return self.qos_max_wait_seconds.enforces_limits

    def enforced_qos_limit(self, provider: Provider) -> QosLimit:
        """The limit a reservation on the provider enforces: unlimited when the router does not enforce limits."""
        return provider.qos_limit if self.enforces_limits else QosLimit(None)

    @property
    def is_ranked_by_load_rate(self) -> bool:
        return self.providers.are_ranked_by_load_rate


class TpmRateLimitState(BaseModel):
    PERIOD_SECONDS: ClassVar[int] = 60

    value: int | None = None
    remaining: int = 0
    reset: int = 0


class TpdRateLimitState(BaseModel):
    PERIOD_SECONDS: ClassVar[int] = 86_400

    value: int | None = None
    remaining: int = 0
    reset: int = 0


class RpmRateLimitState(BaseModel):
    PERIOD_SECONDS: ClassVar[int] = 60

    value: int | None = 0
    remaining: int = 0
    reset: int = 0


class RpdRateLimitState(BaseModel):
    PERIOD_SECONDS: ClassVar[int] = 86_400

    value: int | None = 0
    remaining: int = 0
    reset: int = 0


type RateLimitWindowState = TpmRateLimitState | TpdRateLimitState | RpmRateLimitState | RpdRateLimitState


class RouterRateLimitState(BaseModel):
    tpm: Annotated[TpmRateLimitState, Field(default_factory=TpmRateLimitState)]
    tpd: Annotated[TpdRateLimitState, Field(default_factory=TpdRateLimitState)]
    rpm: Annotated[RpmRateLimitState, Field(default_factory=RpmRateLimitState)]
    rpd: Annotated[RpdRateLimitState, Field(default_factory=RpdRateLimitState)]

    def exceeded_limits(self, prompt_tokens: int) -> list[LimitType]:
        # floor at 1 so a zero-token request is still blocked by a value == 0 limit
        token_cost = max(prompt_tokens, 1)
        costs = {LimitType.TPM: token_cost, LimitType.TPD: token_cost, LimitType.RPM: 1, LimitType.RPD: 1}
        return [limit for limit in LimitType if getattr(self, limit.value).value is not None and getattr(self, limit.value).remaining < costs[limit]]

    @classmethod
    def unlimited(cls) -> "RouterRateLimitState":
        return cls(
            tpm=TpmRateLimitState(value=None),
            tpd=TpdRateLimitState(value=None),
            rpm=RpmRateLimitState(value=None),
            rpd=RpdRateLimitState(value=None),
        )

    def build_limit_headers(self, prompt_tokens: int, charged: bool = True) -> dict[str, str]:
        headers: dict[str, str] = {}
        request_cost = 1 if charged else 0
        token_cost = prompt_tokens if charged else 0

        requests_window = self._most_restrictive_limit(self.rpm, self.rpd)
        if requests_window is not None:
            headers.update(self._window_headers(window=requests_window, family="requests", cost=request_cost))

        tokens_window = self._most_restrictive_limit(self.tpm, self.tpd)
        if tokens_window is not None:
            headers.update(self._window_headers(window=tokens_window, family="tokens", cost=token_cost))

        return headers

    @staticmethod
    def _most_restrictive_limit(*windows: RateLimitWindowState) -> RateLimitWindowState | None:
        configured = [window for window in windows if window.value is not None]
        if not configured:
            return None

        return min(configured, key=lambda window: window.remaining)

    @classmethod
    def _window_headers(cls, window: RateLimitWindowState, family: str, cost: int) -> dict[str, str]:
        return {
            f"x-ratelimit-limit-{family}": str(window.value),
            f"x-ratelimit-remaining-{family}": str(max(0, window.remaining - cost)),
            f"x-ratelimit-reset-{family}": cls._format_duration(
                cls._reset_in_seconds(reset_epoch=window.reset, period_seconds=window.PERIOD_SECONDS)
            ),
        }

    @staticmethod
    def _reset_in_seconds(reset_epoch: float, period_seconds: int) -> int:
        if reset_epoch <= 0:
            # reset 0 means the window has not started: it will last the full period
            return period_seconds

        return max(0, int(reset_epoch - datetime.now(UTC).timestamp()))

    @staticmethod
    def _format_duration(seconds: int) -> str:
        minutes, secs = divmod(seconds, 60)
        hours, minutes = divmod(minutes, 60)
        if hours:
            return f"{hours}h{minutes}m{secs}s"

        if minutes:
            return f"{minutes}m{secs}s"

        return f"{secs}s"
