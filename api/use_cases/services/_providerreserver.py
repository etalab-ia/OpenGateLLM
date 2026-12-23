from collections.abc import Callable
import random
from typing import ClassVar

from api.domain.provider.entities import Provider, ProviderLoads
from api.domain.provider.errors import NoAvailableProviderError
from api.domain.router import (
    ProviderLimitsCannotBeEnforced,
    ProviderReservation,
    ProviderReservationRefused,
    RouterConcurrencyLimiter,
    RouterWaitingQueue,
)
from api.domain.router.entities import Router
from api.domain.user.entities import UserPriority


class ProviderReserver:
    RESERVATION_RETRY_DELAY_SECONDS: ClassVar[float] = 0.5

    def __init__(
        self,
        router_concurrency_limiter: RouterConcurrencyLimiter,
        router_waiting_queue: RouterWaitingQueue,
        random_generator: random.Random,
        monotonic_clock: Callable[[], float],
    ) -> None:
        self.router_concurrency_limiter = router_concurrency_limiter
        self.router_waiting_queue = router_waiting_queue
        self.random_generator = random_generator
        self.monotonic_clock = monotonic_clock

    async def reserve(self, router: Router, request_id: str, priority: UserPriority) -> ProviderReservation | NoAvailableProviderError:
        if not router.open_providers:
            return self._build_no_available_provider_error(router=router)

        deadline = router.qos_max_wait_seconds.deadline_from(now=self.monotonic_clock())
        may_be_queued = False

        try:
            while True:
                result = await self._reserve_first_available_provider(router=router, request_id=request_id, priority=priority)
                match result:
                    case ProviderReservation():
                        return result
                    case ProviderLimitsCannotBeEnforced():
                        return ProviderReservation(provider=self.random_generator.choice(router.open_providers), request_id=request_id)
                    case ProviderReservationRefused():
                        remaining_seconds = deadline - self.monotonic_clock()
                        if remaining_seconds <= 0:
                            return self._build_no_available_provider_error(router=router)
                        may_be_queued = True  # before joining: a request cancelled meanwhile may have its place already
                        await self.router_waiting_queue.join_queue(request_id=request_id, priority=priority, router=router)
                        await self.router_waiting_queue.wait_before_retrying(seconds=min(self.RESERVATION_RETRY_DELAY_SECONDS, remaining_seconds))
                    case unexpected:
                        # Without this arm the loop would spin forever without ever awaiting.
                        raise TypeError(f"Unexpected provider reservation result: {unexpected!r}")
        finally:
            # also on a client disconnect, so that the requests behind are not held back
            if may_be_queued:
                await self.router_waiting_queue.leave_queue(request_id=request_id, router=router)

    def _build_no_available_provider_error(self, router: Router) -> NoAvailableProviderError:
        retry_window = router.qos_max_wait_seconds.shortest_retry_after_seconds
        return NoAvailableProviderError(router_id=router.id, retry_after=self.random_generator.randint(retry_window, 2 * retry_window))

    async def _reserve_first_available_provider(
        self,
        router: Router,
        request_id: str,
        priority: UserPriority,
    ) -> ProviderReservation | ProviderReservationRefused | ProviderLimitsCannotBeEnforced:
        result = await self._order_providers(router=router)
        match result:
            case list(ordered_providers):
                pass
            case limits_cannot_be_enforced:
                return limits_cannot_be_enforced

        for provider in ordered_providers:
            if provider.qos_limit.is_unlimited:
                return ProviderReservation(provider=provider, request_id=request_id)

            result = await self.router_concurrency_limiter.reserve(
                request_id=request_id, priority=priority, provider=provider, limit=router.enforced_qos_limit(provider), router=router
            )
            match result:
                case ProviderReservationRefused():
                    continue
                case reservation_or_limits_cannot_be_enforced:
                    return reservation_or_limits_cannot_be_enforced

        return ProviderReservationRefused()

    async def _order_providers(self, router: Router) -> list[Provider] | ProviderLimitsCannotBeEnforced:
        providers = router.open_providers
        if not router.is_ranked_by_load_rate:
            return self.random_generator.sample(providers, k=len(providers))

        result = await self.router_concurrency_limiter.read_loads(providers=providers)
        match result:
            case ProviderLoads() as loads:
                return loads.sort_by_load_rate(providers, self.random_generator)
            case limits_cannot_be_enforced:
                return limits_cannot_be_enforced

    async def release(self, reservation: ProviderReservation) -> None:
        # await nothing before this: only the limiter is safe from the cancellation of the request
        await self.router_concurrency_limiter.release(reservation=reservation)
