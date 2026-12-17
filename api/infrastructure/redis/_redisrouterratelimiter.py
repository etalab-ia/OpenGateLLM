import logging
import time

from fastapi import BackgroundTasks
from limits import RateLimitItemPerDay, RateLimitItemPerMinute
from limits.aio import storage, strategies
from limits.util import WindowStats
from redis.asyncio import ConnectionPool, Redis, RedisError

from api.domain.plan.entities import PlanPolicy, PlanPolicyLimitType
from api.domain.router import RouterRateLimiter
from api.domain.router.entities import RouterRateLimitState, RpdRateLimitState, RpmRateLimitState, TpdRateLimitState, TpmRateLimitState
from api.infrastructure.configuration import LimitingStrategy

from ._keys import PREFIX__REDIS_RATE_LIMIT

logger = logging.getLogger(__name__)


class RedisRouterRateLimiter(RouterRateLimiter):
    def __init__(self, background_tasks: BackgroundTasks, redis_pool: ConnectionPool, strategy: LimitingStrategy, cached_tokens_discount: float):
        self.background_tasks = background_tasks
        self.cached_tokens_discount = cached_tokens_discount
        self.redis_pool = redis_pool
        self.redis_storage = storage.RedisStorage(uri=self.redis_pool.url, connection_pool=self.redis_pool, implementation="redispy")
        self.redis_client = Redis(connection_pool=redis_pool)

        match strategy:
            case LimitingStrategy.MOVING_WINDOW:
                self.strategy = strategies.MovingWindowRateLimiter(storage=self.redis_storage)
            case LimitingStrategy.FIXED_WINDOW:
                self.strategy = strategies.FixedWindowRateLimiter(storage=self.redis_storage)
            case LimitingStrategy.SLIDING_WINDOW:
                self.strategy = strategies.SlidingWindowCounterRateLimiter(storage=self.redis_storage)

    async def get_rate_limit_state(self, user_id: int, router_policy: PlanPolicy) -> RouterRateLimitState:
        state = RouterRateLimitState(rpm=RpmRateLimitState(), rpd=RpdRateLimitState(), tpm=TpmRateLimitState(), tpd=TpdRateLimitState())

        for limit_type in PlanPolicyLimitType:
            window_state = getattr(state, limit_type.value)
            value = getattr(router_policy, limit_type.value)
            window_state.value = value
            if not value:
                continue

            window = await self._get_window_stats(user_id=user_id, router_id=router_policy.router_id, type=limit_type, value=value)
            window_state.remaining = window.remaining
            window_state.reset = window.reset_time

        return state

    def update_rate_limit_state(
        self, user_id: int, router_policy: PlanPolicy, prompt_tokens: int, completion_tokens: int, cached_tokens: int
    ) -> None:
        self.background_tasks.add_task(
            self._charge,
            user_id=user_id,
            router_policy=router_policy,
            prompt_tokens=prompt_tokens,
            completion_tokens=completion_tokens,
            cached_tokens=cached_tokens,
        )

    async def _charge(self, user_id: int, router_policy: PlanPolicy, prompt_tokens: int, completion_tokens: int, cached_tokens: int) -> None:
        router_id = router_policy.router_id
        await self._hit(user_id=user_id, router_id=router_id, type=PlanPolicyLimitType.RPM, value=router_policy.rpm)
        await self._hit(user_id=user_id, router_id=router_id, type=PlanPolicyLimitType.RPD, value=router_policy.rpd)

        total_tokens = round(prompt_tokens + completion_tokens - self.cached_tokens_discount * cached_tokens)
        if not total_tokens:
            return

        await self._hit(user_id=user_id, router_id=router_id, type=PlanPolicyLimitType.TPM, value=router_policy.tpm, cost=total_tokens)
        await self._hit(user_id=user_id, router_id=router_id, type=PlanPolicyLimitType.TPD, value=router_policy.tpd, cost=total_tokens)

    async def reset(self) -> None:
        try:
            await self.redis_storage.reset()
        except RedisError:
            logger.error(msg="Redis error during rate limit reset.", exc_info=True)

    async def _get_limit(self, type: PlanPolicyLimitType, value: int | None = None) -> RateLimitItemPerMinute | RateLimitItemPerDay | None:
        if value is None:
            return None

        match type:
            case PlanPolicyLimitType.TPM | PlanPolicyLimitType.RPM:
                return RateLimitItemPerMinute(amount=value)
            case PlanPolicyLimitType.TPD | PlanPolicyLimitType.RPD:
                return RateLimitItemPerDay(amount=value)

    async def _delete_key_without_ttl(self, limit: RateLimitItemPerMinute | RateLimitItemPerDay, key: str) -> bool:
        # limits only sets the TTL when it creates the counter: a key left without TTL would block the user forever
        item_key = limit.key_for(key)
        if isinstance(self.strategy, strategies.SlidingWindowCounterRateLimiter):
            item_key = self.redis_storage._current_window_key(item_key)
        full_key = self.redis_storage.bridge.prefixed_key(item_key)
        if await self.redis_client.ttl(full_key) != -1:
            return False

        logger.warning(msg=f"Deleting rate limit key without TTL: {full_key}.")
        await self.redis_client.delete(full_key)
        return True

    async def _get_window_stats(self, user_id: int, router_id: int, type: PlanPolicyLimitType, value: int | None = None) -> WindowStats | None:
        try:
            limit = await self._get_limit(type=type, value=value)
            if limit is None:
                return

            key = f"{PREFIX__REDIS_RATE_LIMIT}:{type.value}:{user_id}:{router_id}"
            window = await self.strategy.get_window_stats(limit, key)
            if window.remaining == 0 and await self._delete_key_without_ttl(limit, key):
                window = await self.strategy.get_window_stats(limit, key)
            if isinstance(self.strategy, strategies.FixedWindowRateLimiter) and window.reset_time <= time.time():
                # the fixed window is not charged yet: report no reset so the header falls back to the window period
                return WindowStats(reset_time=0, remaining=window.remaining)

            return window

        except Exception:
            logger.error(msg=f"Error during rate limit window stats on key {key}.", exc_info=True)

        return None

    async def _hit(self, user_id: int, router_id: int, type: PlanPolicyLimitType, value: int | None = None, cost: int = 1) -> None:
        """
        Charge a cost on the limit of the given type and router, or what is left of it when the cost exceeds it.
        A Redis error is logged, never raised.

        Args:
            user_id(int): The user ID to charge.
            router_id (int): The router ID to charge.
            type(PlanPolicyLimitType): The type of limit to charge.
            value(Optional[int]): The value of the limit. If not provided, nothing is charged.
            cost(int): The cost to charge, defaults to 1.
        """

        limit = await self._get_limit(type=type, value=value)
        if limit is None:
            return

        try:
            key = f"{PREFIX__REDIS_RATE_LIMIT}:{type.value}:{user_id}:{router_id}"
            if await self.strategy.hit(limit, key, cost=cost):
                return

            # Nothing is left to charge when the hit fails with a cost of 1 or on a zero limit, nor on a fixed window,
            # which increments its counter by the full cost even when the hit fails.
            if cost == 1 or limit.amount == 0 or isinstance(self.strategy, strategies.FixedWindowRateLimiter):
                return

            # The moving and sliding windows refuse a cost larger than what is left and then record nothing, so a
            # request that consumed more tokens than the window had left would be free: charge what is left instead.
            window = await self.strategy.get_window_stats(limit, key)
            if window.remaining > 0:
                await self.strategy.hit(limit, key, cost=min(cost, window.remaining))

        except Exception:
            logger.error(msg=f"Error during rate limit hit on key {key}.", exc_info=True)
