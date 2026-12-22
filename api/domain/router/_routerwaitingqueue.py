from abc import ABC, abstractmethod

from api.domain.router.entities import Router
from api.domain.user.entities import UserPriority


class RouterWaitingQueue(ABC):
    @abstractmethod
    async def join_queue(self, request_id: str, priority: UserPriority, router: Router) -> None:
        """Take a place in the queue of the router, behind the waiting requests of a higher or the same priority, or keep
        the one the request holds.

        Each call renews the place: a place that is not renewed expires, so that a request lost by a stopped instance
        stops holding back the others.
        """

    @abstractmethod
    async def leave_queue(self, request_id: str, router: Router) -> None:
        """Free the place of the request, even when the request is cancelled. Without effect when it holds none."""

    @abstractmethod
    async def wait_for_capacity(self, seconds: float) -> None:
        """Pause before the next reservation attempt, for at most `seconds`."""
