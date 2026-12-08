import time

from fastapi import BackgroundTasks
import pytest
from redis.asyncio import Redis as AsyncRedis

from api.domain.role.entities import Limit, LimitType
from api.infrastructure.configuration import LimitingStrategy
from api.infrastructure.redis import RedisRouterRateLimiter
from api.infrastructure.redis._keys import PREFIX__REDIS_RATE_LIMIT


def limits_factory(router_id: int, rpm: int | None = None, rpd: int | None = None, tpm: int | None = None, tpd: int | None = None) -> list[Limit]:
    limits = []
    if rpm is not None:
        limits.append(Limit(router_id=router_id, type=LimitType.RPM, value=rpm))
    if rpd is not None:
        limits.append(Limit(router_id=router_id, type=LimitType.RPD, value=rpd))
    if tpm is not None:
        limits.append(Limit(router_id=router_id, type=LimitType.TPM, value=tpm))
    if tpd is not None:
        limits.append(Limit(router_id=router_id, type=LimitType.TPD, value=tpd))
    return limits


@pytest.fixture
def background_tasks():
    return BackgroundTasks()


@pytest.fixture
def rate_limiter(test_redis_pool, background_tasks):
    return RedisRouterRateLimiter(
        background_tasks=background_tasks, redis_pool=test_redis_pool, strategy=LimitingStrategy.MOVING_WINDOW, cached_tokens_discount=0.8
    )


@pytest.fixture
def fixed_window_rate_limiter(test_redis_pool, background_tasks):
    return RedisRouterRateLimiter(
        background_tasks=background_tasks, redis_pool=test_redis_pool, strategy=LimitingStrategy.FIXED_WINDOW, cached_tokens_discount=0.8
    )


@pytest.fixture
def sliding_window_rate_limiter(test_redis_pool, background_tasks):
    return RedisRouterRateLimiter(
        background_tasks=background_tasks, redis_pool=test_redis_pool, strategy=LimitingStrategy.SLIDING_WINDOW, cached_tokens_discount=0.8
    )


@pytest.fixture
def redis_client(test_redis_pool):
    return AsyncRedis(connection_pool=test_redis_pool)


@pytest.mark.asyncio(loop_scope="session")
class TestRedisRouterRateLimiter:
    async def test_get_rate_limit_state_returns_full_remaining_when_no_usage(self, rate_limiter: RedisRouterRateLimiter, redis_client: AsyncRedis):
        # Arrange
        user_id = 1001
        router_id = 2001
        limits = limits_factory(router_id=router_id, rpm=10)

        # Act
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.rpm.value == 10
        assert result.rpm.remaining == 10
        assert result.rpm.reset > time.time()

    async def test_get_rate_limit_state_reports_no_reset_for_a_fixed_window_that_has_not_started(
        self, fixed_window_rate_limiter: RedisRouterRateLimiter
    ):
        # Arrange
        user_id = 1011
        router_id = 2011
        limits = limits_factory(router_id=router_id, rpm=10)

        # Act
        result = await fixed_window_rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.rpm.remaining == 10
        assert result.rpm.reset == 0

    async def test_get_rate_limit_state_keeps_the_reset_for_a_sliding_window_that_has_not_started(
        self, sliding_window_rate_limiter: RedisRouterRateLimiter
    ):
        # Arrange
        user_id = 1012
        router_id = 2012
        limits = limits_factory(router_id=router_id, rpm=10)

        # Act
        result = await sliding_window_rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.rpm.remaining == 10
        assert result.rpm.reset > 0

    async def test_get_rate_limit_state_releases_a_fixed_window_key_without_ttl(
        self, fixed_window_rate_limiter: RedisRouterRateLimiter, redis_client: AsyncRedis
    ):
        # Arrange
        user_id, router_id = 1, 1
        limits = limits_factory(router_id=router_id, tpm=100)
        key = f"LIMITS:LIMITER/{PREFIX__REDIS_RATE_LIMIT}:{LimitType.TPM.value}:{user_id}:{router_id}/100/1/minute"
        await redis_client.set(key, 500)

        # Act
        result = await fixed_window_rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.tpm.remaining == 100
        assert await redis_client.exists(key) == 0

    async def test_get_rate_limit_state_keeps_an_exhausted_fixed_window_key_with_ttl(
        self, fixed_window_rate_limiter: RedisRouterRateLimiter, redis_client: AsyncRedis
    ):
        # Arrange
        user_id, router_id = 1, 1
        limits = limits_factory(router_id=router_id, tpm=100)
        key = f"LIMITS:LIMITER/{PREFIX__REDIS_RATE_LIMIT}:{LimitType.TPM.value}:{user_id}:{router_id}/100/1/minute"
        await redis_client.set(key, 500, ex=60)

        # Act
        result = await fixed_window_rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.tpm.remaining == 0
        assert await redis_client.get(key) == b"500"

    async def test_get_rate_limit_state_releases_a_sliding_window_key_without_ttl(
        self, sliding_window_rate_limiter: RedisRouterRateLimiter, redis_client: AsyncRedis
    ):
        # Arrange
        user_id, router_id = 1, 1
        limits = limits_factory(router_id=router_id, tpm=100)
        key = f"LIMITS:{{LIMITER/{PREFIX__REDIS_RATE_LIMIT}:{LimitType.TPM.value}:{user_id}:{router_id}/100/1/minute}}"
        await redis_client.set(key, 500)

        # Act
        result = await sliding_window_rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.tpm.remaining == 100
        assert await redis_client.exists(key) == 0

    async def test_get_rate_limit_state_skips_zero_value_limits(self, rate_limiter: RedisRouterRateLimiter):
        # Arrange
        user_id = 1002
        router_id = 2002
        limits = limits_factory(router_id=router_id, rpm=0, tpm=50)

        # Act
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.rpm.value == 0
        assert result.rpm.remaining == 0
        assert result.rpm.reset == 0
        assert result.tpm.value == 50
        assert result.tpm.remaining == 50
        assert result.tpm.reset > time.time()
        assert LimitType.RPM.value in result.exceeded_limits(prompt_tokens=0)
        assert LimitType.TPM.value not in result.exceeded_limits(prompt_tokens=0)

    async def test_update_rate_limit_state_decrements_rpm_remaining(self, rate_limiter: RedisRouterRateLimiter, background_tasks: BackgroundTasks):
        # Arrange
        user_id = 1003
        router_id = 2003
        limits = limits_factory(router_id=router_id, rpm=5)

        # Act
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=0, completion_tokens=10, cached_tokens=0
        )
        await background_tasks()
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.rpm.remaining == 4
        assert result.rpm.reset > time.time()

    async def test_update_rate_limit_state_without_tokens_does_not_hit_tpm(
        self, rate_limiter: RedisRouterRateLimiter, background_tasks: BackgroundTasks
    ):
        # Arrange
        user_id = 1004
        router_id = 2004
        limits = limits_factory(router_id=router_id, rpm=10, tpm=100)

        # Act
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=0, completion_tokens=0, cached_tokens=0
        )
        await background_tasks()
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.rpm.remaining == 9
        assert result.rpm.reset > time.time()
        assert result.tpm.remaining == 100
        assert result.tpm.reset > time.time()

    async def test_update_rate_limit_state_decrements_tpm_and_tpd_remaining_by_prompt_plus_completion_tokens(
        self, rate_limiter: RedisRouterRateLimiter, background_tasks: BackgroundTasks
    ):
        # Arrange
        user_id = 1005
        router_id = 2005
        limits = limits_factory(router_id=router_id, rpm=10, tpm=50, tpd=200)

        # Act
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=12, completion_tokens=8, cached_tokens=0
        )
        await background_tasks()
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.tpm.remaining == 30
        assert result.tpm.reset > time.time()
        assert result.tpd.remaining == 180
        assert result.tpd.reset > time.time()

    async def test_update_rate_limit_state_discounts_cached_tokens_from_tpm_and_tpd(
        self, rate_limiter: RedisRouterRateLimiter, background_tasks: BackgroundTasks
    ):
        # Arrange
        user_id = 1010
        router_id = 2010
        limits = limits_factory(router_id=router_id, rpm=10, tpm=50, tpd=200)

        # Act
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=12, completion_tokens=8, cached_tokens=10
        )
        await background_tasks()
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.tpm.remaining == 38
        assert result.tpd.remaining == 188

    async def test_update_rate_limit_state_decrements_tpm_and_tpd_remaining_with_completion_tokens_only(
        self, rate_limiter: RedisRouterRateLimiter, background_tasks: BackgroundTasks
    ):
        # Arrange
        user_id = 1008
        router_id = 2008
        limits = limits_factory(router_id=router_id, rpm=10, tpm=50, tpd=200)

        # Act
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=0, completion_tokens=8, cached_tokens=0
        )
        await background_tasks()
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.tpm.remaining == 42
        assert result.tpd.remaining == 192

    async def test_update_rate_limit_state_writes_nothing_before_background_tasks_run(
        self, rate_limiter: RedisRouterRateLimiter, background_tasks: BackgroundTasks
    ):
        # Arrange
        user_id = 1009
        router_id = 2009
        limits = limits_factory(router_id=router_id, rpm=5)

        # Act
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=0, completion_tokens=0, cached_tokens=0
        )
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert len(background_tasks.tasks) == 1
        assert result.rpm.remaining == 5

    async def test_multiple_updates_rate_limit_state_decrements_rpm_remaining(
        self, rate_limiter: RedisRouterRateLimiter, background_tasks: BackgroundTasks
    ):
        # Arrange
        user_id = 1006
        router_id = 2006
        limits = limits_factory(router_id=router_id, rpm=2)

        # Act
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=0, completion_tokens=0, cached_tokens=0
        )
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=0, completion_tokens=0, cached_tokens=0
        )
        await background_tasks()
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.rpm.remaining == 0
        assert result.rpm.reset > time.time()
        assert LimitType.RPM.value in result.exceeded_limits(prompt_tokens=0)

    async def test_get_rate_limit_state_exceeds_tpm_when_prompt_is_larger_than_remaining(
        self, rate_limiter: RedisRouterRateLimiter, background_tasks: BackgroundTasks
    ):
        # Arrange
        user_id = 1008
        router_id = 2008
        limits = limits_factory(router_id=router_id, rpm=10, tpm=50)
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=30, completion_tokens=0, cached_tokens=0
        )
        await background_tasks()

        # Act
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.tpm.remaining == 20
        assert LimitType.TPM.value in result.exceeded_limits(prompt_tokens=25)
        assert LimitType.RPM.value not in result.exceeded_limits(prompt_tokens=25)

    @pytest.mark.parametrize("strategy", list(LimitingStrategy))
    async def test_should_exhaust_tpm_and_tpd_when_charged_tokens_exceed_remaining(
        self, test_redis_pool, background_tasks: BackgroundTasks, strategy: LimitingStrategy
    ):
        # Arrange
        rate_limiter = RedisRouterRateLimiter(
            background_tasks=background_tasks, redis_pool=test_redis_pool, strategy=strategy, cached_tokens_discount=0.8
        )
        user_id = 1013
        router_id = 2013
        limits = limits_factory(router_id=router_id, rpm=10, tpm=50, tpd=200)
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=30, completion_tokens=0, cached_tokens=0
        )
        await background_tasks()

        # Act
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=10, completion_tokens=290, cached_tokens=0
        )
        await background_tasks()
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert result.tpm.remaining == 0
        assert result.tpd.remaining == 0
        assert LimitType.TPM.value in result.exceeded_limits(prompt_tokens=1)
        assert LimitType.TPD.value in result.exceeded_limits(prompt_tokens=1)

    async def test_reset_clears_rate_limit_state(
        self, rate_limiter: RedisRouterRateLimiter, background_tasks: BackgroundTasks, redis_client: AsyncRedis
    ):
        # Arrange
        user_id = 1007
        router_id = 2007
        limits = limits_factory(router_id=router_id, rpm=5)
        rate_limiter.update_rate_limit_state(
            user_id=user_id, router_limits=limits, router_id=router_id, prompt_tokens=0, completion_tokens=0, cached_tokens=0
        )
        await background_tasks()
        assert await redis_client.keys("LIMITS*")

        # Act
        await rate_limiter.reset()
        result = await rate_limiter.get_rate_limit_state(user_id=user_id, router_limits=limits, router_id=router_id)

        # Assert
        assert await redis_client.keys("LIMITS*") == []
        assert result.rpm.remaining == 5
        assert result.rpm.reset > time.time()
