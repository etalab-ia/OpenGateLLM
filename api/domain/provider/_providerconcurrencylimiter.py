from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import TYPE_CHECKING

from api.domain.provider.entities import Provider, ProviderLoads, QosLimit

if TYPE_CHECKING:
    # router.entities imports provider.entities: a runtime import would be circular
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


type ProviderReservationResult = ProviderReservation | ProviderReservationRefused


class ProviderConcurrencyLimiter(ABC):
    @abstractmethod
    async def read_loads(self, providers: list[Provider]) -> ProviderLoads | ProviderLimitsCannotBeEnforced:
        pass

    @abstractmethod
    async def reserve(
        self, request_id: str, provider: Provider, limit: QosLimit, router: "Router"
    ) -> ProviderReservation | ProviderReservationRefused | ProviderLimitsCannotBeEnforced:
        """Hold a place on the provider until release() is called, unless it already holds `limit` requests, or the
        requests ahead of this one in the queue of the router take every free place of its open providers.

        A request ahead is one that joined the queue before it; a request outside the queue has the whole queue ahead.
        A reservation takes the request out of the queue. request_id identifies the reservation and must be unique per
        request. An unlimited `limit` is not enforced, nor is the queue.
        """

    @abstractmethod
    async def join_queue(self, request_id: str, router: "Router") -> None:
        """Take a place at the end of the queue of the router, or keep the one the request holds.

        Each call renews the place: a place that is not renewed expires, so that a request lost by a stopped instance
        stops holding back the others.
        """

    @abstractmethod
    async def leave_queue(self, request_id: str, router: "Router") -> None:
        pass

    @abstractmethod
    async def release(self, reservation: ProviderReservation) -> None:
        pass

    @abstractmethod
    async def wait_for_capacity(self, seconds: float) -> None:
        """Pause before the next reservation attempt, for at most `seconds`."""
