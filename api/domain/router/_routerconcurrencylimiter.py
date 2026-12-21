from abc import ABC, abstractmethod
from dataclasses import dataclass

from api.domain.provider.entities import Provider, ProviderLoads, QosLimit
from api.domain.router.entities import Router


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
        self, request_id: str, provider: Provider, limit: QosLimit, router: Router
    ) -> ProviderReservation | ProviderReservationRefused | ProviderLimitsCannotBeEnforced:
        """Hold a place on the provider until release() is called, unless it already holds `limit` requests, or the
        requests ahead of this one in the queue of the router take every free place of its open providers.

        A request ahead is one that joined the queue before it; a request outside the queue has the whole queue ahead.
        A reservation takes the request out of the queue. request_id identifies the reservation and must be unique per
        request. An unlimited `limit` is not enforced, nor is the queue.

        Runs to its end even when the request is cancelled meanwhile, so that the caller always knows if it holds a place.
        """

    @abstractmethod
    async def release(self, reservation: ProviderReservation) -> None:
        """Free the place on the provider, even when the request is cancelled."""
