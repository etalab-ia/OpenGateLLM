from abc import ABC, abstractmethod
from dataclasses import dataclass

from api.domain.provider.entities import Provider, ProviderLoads, QosLimit
from api.domain.router.entities import Router
from api.domain.user.entities import UserPriority


@dataclass(frozen=True)
class ProviderReservation:
    provider: Provider
    request_id: str


@dataclass(frozen=True)
class ProviderReservationRefused:
    pass


@dataclass(frozen=True)
class ProviderLimitsCannotBeEnforced:
    pass


class RouterConcurrencyLimiter(ABC):
    @abstractmethod
    async def read_loads(self, providers: list[Provider]) -> ProviderLoads | ProviderLimitsCannotBeEnforced:
        pass

    @abstractmethod
    async def reserve(
        self, request_id: str, priority: UserPriority, provider: Provider, limit: QosLimit, router: Router
    ) -> ProviderReservation | ProviderReservationRefused | ProviderLimitsCannotBeEnforced:
        """Hold a place on the provider until release() is called, unless it is full, or the requests ahead in the queue of
        the router take every free place of its open providers.

        A request outside the queue has ahead the waiting requests of a higher or the same priority. An unlimited `limit`
        enforces neither the provider limit nor the queue.

        Runs to its end even when the request is cancelled, so that the caller always knows if it holds a place.
        """

    @abstractmethod
    async def release(self, reservation: ProviderReservation) -> None:
        """Free the place on the provider, even when the request is cancelled."""
