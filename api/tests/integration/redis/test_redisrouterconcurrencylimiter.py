import asyncio
from datetime import UTC, datetime
import logging
from unittest.mock import AsyncMock, create_autospec

import anyio
import pytest
import pytest_asyncio
import redis.asyncio as redis
from redis.exceptions import RedisError

from api.domain.provider.entities import Provider, ProviderLoads, ProviderType, QosLimit
from api.domain.router import ProviderLimitsCannotBeEnforced, ProviderReservation, ProviderReservationRefused
from api.domain.router.entities import Router
from api.domain.user.entities import UserPriority
from api.infrastructure.redis import RedisCommandDeniedError, RedisRouterConcurrencyLimiter, RedisRouterWaitingQueue
from api.tests.unit.use_case.factories import RouterFactory


def provider(provider_id: int, qos_limit: int | None = None) -> Provider:
    return Provider(
        id=provider_id,
        router_id=1,
        user_id=1,
        type=ProviderType.VLLM,
        url="http://test",
        timeout=30,
        model_name=f"test-model-{provider_id}",
        qos_limit=qos_limit,
        created=datetime.now(tz=UTC),
        updated=datetime.now(tz=UTC),
    )


def router_of(*providers: Provider) -> Router:
    return RouterFactory(id=1, providers=list(providers))


@pytest.fixture
def router_concurrency_limiter(redis_client):
    router_concurrency_limiter = RedisRouterConcurrencyLimiter(redis_client=redis_client)
    yield router_concurrency_limiter
    for heartbeat in router_concurrency_limiter._heartbeats.values():
        heartbeat.cancel()


@pytest.fixture
def create_provider_with_load(router_concurrency_limiter, redis_client):
    async def create_provider_with_load(provider_id: int, qos_limit: int | None = None, ongoing_load: int = 0, expired_load: int = 0) -> Provider:
        seconds, microseconds = await redis_client.time()
        ongoing_reservation_expiry = seconds * 1000 + microseconds // 1000 + 60_000
        expired_reservation_expiry = 0
        reservations = {f"ongoing-{provider_id}-{index}": ongoing_reservation_expiry for index in range(ongoing_load)}
        reservations |= {f"expired-{provider_id}-{index}": expired_reservation_expiry for index in range(expired_load)}
        if reservations:
            await redis_client.zadd(router_concurrency_limiter._load_key(provider_id), reservations)
        return provider(provider_id=provider_id, qos_limit=qos_limit)

    return create_provider_with_load


@pytest.fixture
def read_reservation_expiry(router_concurrency_limiter, redis_client):
    async def read_reservation_expiry(provider: Provider, request_id: str) -> float | None:
        return await redis_client.zscore(router_concurrency_limiter._load_key(provider.id), request_id)

    return read_reservation_expiry


@pytest.fixture
def reserve_a_provider(router_concurrency_limiter):
    async def reserve_a_provider(request_id: str) -> ProviderReservation | ProviderReservationRefused | ProviderLimitsCannotBeEnforced:
        return await router_concurrency_limiter.reserve(
            request_id=request_id, priority=UserPriority(), provider=provider(1), limit=QosLimit(None), router=router_of(provider(1))
        )

    return reserve_a_provider


@pytest.fixture
def wait_for_next_reservation_expiry(read_reservation_expiry):
    async def wait_for_next_reservation_expiry(provider: Provider, request_id: str, current_expiry: float) -> float:
        async def next_reservation_expiry() -> float:
            while (expiry := await read_reservation_expiry(provider, request_id=request_id)) == current_expiry:
                await asyncio.sleep(0.005)
            return expiry

        return await asyncio.wait_for(next_reservation_expiry(), timeout=1)

    return wait_for_next_reservation_expiry


class RedisOutage:
    def __init__(self, router_concurrency_limiter: RedisRouterConcurrencyLimiter, monkeypatch: pytest.MonkeyPatch):
        self._monkeypatch = monkeypatch
        self._operations_on_a_reachable_redis = [
            (router_concurrency_limiter, "_try_reserve_script", router_concurrency_limiter._try_reserve_script),
            (router_concurrency_limiter.redis_client, "time", router_concurrency_limiter.redis_client.time),
            (router_concurrency_limiter.redis_client, "zrem", router_concurrency_limiter.redis_client.zrem),
        ]

    def start(self) -> None:
        for target, name, _ in self._operations_on_a_reachable_redis:
            self._monkeypatch.setattr(target, name, AsyncMock(side_effect=RedisError("unavailable")))

    def end(self) -> None:
        for target, name, operation in self._operations_on_a_reachable_redis:
            self._monkeypatch.setattr(target, name, operation)


@pytest.fixture
def redis_outage(router_concurrency_limiter, monkeypatch):
    return RedisOutage(router_concurrency_limiter, monkeypatch)


@pytest.mark.asyncio(loop_scope="session")
class TestReservation:
    async def test_reserve_should_hold_a_reservation_until_release_when_the_provider_has_room(self, router_concurrency_limiter, redis_client):
        # ARRANGE
        available_provider = provider(provider_id=1)
        provider_load_key = router_concurrency_limiter._load_key(available_provider.id)

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="request-1", priority=UserPriority(), provider=available_provider, limit=QosLimit(None), router=router_of(available_provider)
        )
        provider_load_while_reserved = await redis_client.zcard(provider_load_key)
        await router_concurrency_limiter.release(reservation=result)
        provider_load_after_release = await redis_client.zcard(provider_load_key)

        # ASSERT
        assert result == ProviderReservation(provider=available_provider, request_id="request-1")
        assert provider_load_while_reserved == 1
        assert provider_load_after_release == 0

    async def test_reserve_should_refuse_a_reservation_when_the_limit_is_reached(self, router_concurrency_limiter, create_provider_with_load):
        # ARRANGE
        full_provider = await create_provider_with_load(1, ongoing_load=1)

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="request-1", priority=UserPriority(), provider=full_provider, limit=QosLimit(1), router=router_of(full_provider)
        )

        # ASSERT
        assert result == ProviderReservationRefused()

    async def test_reserve_should_accept_a_reservation_beyond_the_provider_limit_when_no_limit_is_given(
        self, router_concurrency_limiter, create_provider_with_load, redis_client
    ):
        # ARRANGE
        full_provider = await create_provider_with_load(1, qos_limit=1, ongoing_load=1)

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="request-1", priority=UserPriority(), provider=full_provider, limit=QosLimit(None), router=router_of(full_provider)
        )

        # ASSERT
        provider_load = await redis_client.zcard(router_concurrency_limiter._load_key(full_provider.id))
        assert result == ProviderReservation(provider=full_provider, request_id="request-1")
        assert provider_load == 2

    async def test_reserve_should_ignore_expired_reservations_when_checking_the_limit(self, router_concurrency_limiter, create_provider_with_load):
        # ARRANGE
        provider_filled_with_expired_reservations = await create_provider_with_load(1, expired_load=1)

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="request-1",
            priority=UserPriority(),
            provider=provider_filled_with_expired_reservations,
            limit=QosLimit(1),
            router=router_of(provider_filled_with_expired_reservations),
        )

        # ASSERT
        assert result == ProviderReservation(provider=provider_filled_with_expired_reservations, request_id="request-1")

    async def test_reserve_should_not_exceed_the_limit_when_reservations_arrive_concurrently(self, router_concurrency_limiter):
        # ARRANGE
        provider_with_three_reservation_slots = provider(1)

        # ACT
        attempted_reservations = await asyncio.gather(
            *[
                router_concurrency_limiter.reserve(
                    request_id=f"request-{index}",
                    priority=UserPriority(),
                    provider=provider_with_three_reservation_slots,
                    limit=QosLimit(3),
                    router=router_of(provider_with_three_reservation_slots),
                )
                for index in range(10)
            ]
        )

        # ASSERT
        accepted_reservations = [reservation for reservation in attempted_reservations if isinstance(reservation, ProviderReservation)]
        assert len(accepted_reservations) == 3
        assert attempted_reservations.count(ProviderReservationRefused()) == 7

    async def test_read_loads_should_count_only_the_reservations_in_progress(self, router_concurrency_limiter, create_provider_with_load):
        # ARRANGE
        busy_provider = await create_provider_with_load(1, ongoing_load=2, expired_load=3)
        idle_provider = await create_provider_with_load(2)

        # ACT
        result = await router_concurrency_limiter.read_loads(providers=[busy_provider, idle_provider])

        # ASSERT
        assert result == ProviderLoads(load_by_provider_id={1: 2, 2: 0})

    async def test_release_should_free_every_reservation_when_clients_disconnect_one_after_the_other(self, router_concurrency_limiter):
        # The release of the first client is cancelled while it waits for its reply, which closes its Redis connection.
        # The release of the second client then gets that connection from the pool, and has to open it again.
        # ARRANGE
        reserved_provider = provider(1)
        reservations = [
            await router_concurrency_limiter.reserve(
                request_id=request_id, priority=UserPriority(), provider=reserved_provider, limit=QosLimit(None), router=router_of(reserved_provider)
            )
            for request_id in ("request-1", "request-2")
        ]

        # ACT
        for reservation in reservations:
            with anyio.CancelScope() as request_scope:
                request_scope.cancel()
                await router_concurrency_limiter.release(reservation=reservation)

        # ASSERT
        assert await router_concurrency_limiter.read_loads(providers=[reserved_provider]) == ProviderLoads(load_by_provider_id={1: 0})

    async def test_reserve_should_leave_no_reservation_when_the_client_disconnects_at_any_moment(
        self, router_concurrency_limiter, read_reservation_expiry, client_disconnecting
    ):
        # ARRANGE
        reserved_provider = provider(1, qos_limit=1)

        # ACT
        async with client_disconnecting():
            reservation = await router_concurrency_limiter.reserve(
                request_id="request-1", priority=UserPriority(), provider=reserved_provider, limit=QosLimit(1), router=router_of(reserved_provider)
            )
            await router_concurrency_limiter.release(reservation=reservation)

        # ASSERT
        assert await read_reservation_expiry(reserved_provider, request_id="request-1") is None


@pytest.mark.asyncio(loop_scope="session")
class TestHeartbeat:
    async def test_heartbeat_should_extend_the_reservation_when_it_has_ticked(
        self, router_concurrency_limiter, read_reservation_expiry, wait_for_next_reservation_expiry, redis_client
    ):
        # ARRANGE
        router_concurrency_limiter.HEARTBEAT_INTERVAL_SECONDS = 0.01
        reserved_provider = provider(1)
        await router_concurrency_limiter.reserve(
            request_id="request-1", priority=UserPriority(), provider=reserved_provider, limit=QosLimit(None), router=router_of(reserved_provider)
        )
        expiry_at_reservation = await read_reservation_expiry(reserved_provider, request_id="request-1")

        # ACT
        expiry_after_heartbeat = await wait_for_next_reservation_expiry(
            reserved_provider, request_id="request-1", current_expiry=expiry_at_reservation
        )

        # ASSERT
        provider_load = await redis_client.zcard(router_concurrency_limiter._load_key(reserved_provider.id))
        assert expiry_after_heartbeat > expiry_at_reservation
        assert provider_load == 1

    async def test_heartbeat_should_keep_extending_the_reservation_when_a_renewal_has_failed(
        self, router_concurrency_limiter, read_reservation_expiry, wait_for_next_reservation_expiry, monkeypatch
    ):
        # ARRANGE
        router_concurrency_limiter.HEARTBEAT_INTERVAL_SECONDS = 0.01
        reserved_provider = provider(1)
        await router_concurrency_limiter.reserve(
            request_id="request-1", priority=UserPriority(), provider=reserved_provider, limit=QosLimit(None), router=router_of(reserved_provider)
        )
        expiry_at_reservation = await read_reservation_expiry(reserved_provider, request_id="request-1")

        redis_time = router_concurrency_limiter.redis_client.time
        failed_heartbeats = 0

        async def redis_time_failing_on_the_first_heartbeat():
            nonlocal failed_heartbeats
            if failed_heartbeats == 0:
                failed_heartbeats += 1
                raise RedisError("unavailable")
            return await redis_time()

        monkeypatch.setattr(router_concurrency_limiter.redis_client, "time", redis_time_failing_on_the_first_heartbeat)

        # ACT
        expiry_after_heartbeat = await wait_for_next_reservation_expiry(
            reserved_provider, request_id="request-1", current_expiry=expiry_at_reservation
        )

        # ASSERT
        assert failed_heartbeats == 1
        assert expiry_after_heartbeat > expiry_at_reservation

    async def test_release_should_stop_the_heartbeat_of_the_reservation(self, router_concurrency_limiter):
        # ARRANGE
        reservation = await router_concurrency_limiter.reserve(
            request_id="request-1", priority=UserPriority(), provider=provider(1), limit=QosLimit(None), router=router_of(provider(1))
        )
        heartbeat = router_concurrency_limiter._heartbeats["request-1"]

        # ACT
        await router_concurrency_limiter.release(reservation=reservation)

        # ASSERT
        assert heartbeat.done()


@pytest.mark.asyncio(loop_scope="session")
class TestRedisOutage:
    async def test_reserve_should_report_that_limits_cannot_be_enforced_without_reserving_when_redis_is_unreachable(
        self, router_concurrency_limiter, read_reservation_expiry, redis_outage
    ):
        # ARRANGE
        reserved_provider = provider(1)
        redis_outage.start()

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="request-1", priority=UserPriority(), provider=reserved_provider, limit=QosLimit(1), router=router_of(reserved_provider)
        )

        # ASSERT
        assert result == ProviderLimitsCannotBeEnforced()
        assert await read_reservation_expiry(reserved_provider, request_id="request-1") is None
        assert "request-1" not in router_concurrency_limiter._heartbeats

    async def test_read_loads_should_report_that_limits_cannot_be_enforced_when_redis_is_unreachable(self, router_concurrency_limiter, redis_outage):
        # ARRANGE
        redis_outage.start()

        # ACT
        result = await router_concurrency_limiter.read_loads(providers=[provider(1)])

        # ASSERT
        assert result == ProviderLimitsCannotBeEnforced()

    async def test_release_should_skip_redis_when_the_reservation_was_made_while_redis_was_unreachable(
        self, router_concurrency_limiter, reserve_a_provider, redis_outage, monkeypatch
    ):
        # ARRANGE
        mock_reservation_removal = create_autospec(router_concurrency_limiter.redis_client.zrem)
        redis_outage.start()
        await reserve_a_provider(request_id="request-1")
        reservation_made_during_the_outage = ProviderReservation(provider=provider(1), request_id="request-1")
        monkeypatch.setattr(router_concurrency_limiter.redis_client, "zrem", mock_reservation_removal)

        # ACT
        await router_concurrency_limiter.release(reservation=reservation_made_during_the_outage)

        # ASSERT
        mock_reservation_removal.assert_not_called()

    async def test_reserve_should_log_a_single_error_when_several_requests_hit_a_redis_outage(self, reserve_a_provider, redis_outage, caplog):
        # ARRANGE
        redis_outage.start()

        # ACT
        with caplog.at_level(logging.INFO, logger="api.infrastructure.redis"):
            for index in range(3):
                await reserve_a_provider(request_id=f"request-{index}")

        # ASSERT
        logs = [(record.levelno, record.getMessage()) for record in caplog.records]
        assert logs == [(logging.ERROR, "Redis is unreachable: provider limits are no longer enforced.")]

    async def test_reserve_should_log_the_next_outage_from_scratch_when_redis_has_been_reachable_again(
        self, reserve_a_provider, redis_outage, caplog
    ):
        # ARRANGE
        redis_outage.start()
        await reserve_a_provider(request_id="first-outage-1")
        await reserve_a_provider(request_id="first-outage-2")
        redis_outage.end()
        await reserve_a_provider(request_id="between-outages")
        caplog.clear()

        # ACT
        with caplog.at_level(logging.INFO, logger="api.infrastructure.redis"):
            redis_outage.start()
            await reserve_a_provider(request_id="second-outage")
            redis_outage.end()
            await reserve_a_provider(request_id="after-outages")

        # ASSERT
        logs = [(record.levelno, record.getMessage()) for record in caplog.records]
        assert logs == [
            (logging.ERROR, "Redis is unreachable: provider limits are no longer enforced."),
            (logging.INFO, "Redis is reachable again: 1 requests were forwarded without provider limits."),
        ]

    async def test_heartbeat_should_log_a_failed_renewal_at_debug_level_when_redis_is_unreachable(
        self, router_concurrency_limiter, reserve_a_provider, redis_outage, caplog
    ):
        # ARRANGE
        router_concurrency_limiter.HEARTBEAT_INTERVAL_SECONDS = 0.01
        await reserve_a_provider(request_id="request-1")
        redis_outage.start()
        await reserve_a_provider(request_id="request-revealing-the-outage")
        caplog.clear()

        async def first_failed_renewal() -> logging.LogRecord:
            while not (failed_renewals := [record for record in caplog.records if record.getMessage().startswith("Failed to renew")]):
                await asyncio.sleep(0.005)
            return failed_renewals[0]

        # ACT
        with caplog.at_level(logging.DEBUG, logger="api.infrastructure.redis"):
            failed_renewal = await asyncio.wait_for(first_failed_renewal(), timeout=1)

        # ASSERT
        assert (failed_renewal.levelno, failed_renewal.getMessage()) == (
            logging.DEBUG,
            "Failed to renew the provider reservation of request request-1.",
        )

    async def test_release_should_log_a_failed_release_at_debug_level_when_redis_is_unreachable(
        self, router_concurrency_limiter, reserve_a_provider, redis_outage, caplog
    ):
        # ARRANGE
        reservation_made_before_the_outage = await reserve_a_provider(request_id="request-1")
        redis_outage.start()
        await reserve_a_provider(request_id="request-revealing-the-outage")
        caplog.clear()

        # ACT
        with caplog.at_level(logging.DEBUG, logger="api.infrastructure.redis"):
            await router_concurrency_limiter.release(reservation=reservation_made_before_the_outage)

        # ASSERT
        logs = [(record.levelno, record.getMessage()) for record in caplog.records]
        assert logs == [(logging.DEBUG, "Failed to release the provider reservation of request request-1.")]


@pytest.mark.asyncio(loop_scope="session")
class TestQueue:
    async def test_reserve_should_refuse_a_request_outside_the_queue_when_the_requests_in_the_queue_take_every_free_place(
        self, router_concurrency_limiter, router_waiting_queue
    ):
        # ARRANGE
        provider_with_one_free_place = provider(1, qos_limit=1)
        router = router_of(provider_with_one_free_place)
        await router_waiting_queue.join_queue(request_id="waiting-request", priority=UserPriority(), router=router)

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="new-request", priority=UserPriority(), provider=provider_with_one_free_place, limit=QosLimit(1), router=router
        )

        # ASSERT
        assert result == ProviderReservationRefused()

    async def test_reserve_should_take_the_request_out_of_the_queue_when_it_reserves(
        self, router_concurrency_limiter, router_waiting_queue, read_queue
    ):
        # ARRANGE
        provider_with_one_free_place = provider(1, qos_limit=1)
        router = router_of(provider_with_one_free_place)
        await router_waiting_queue.join_queue(request_id="waiting-request", priority=UserPriority(), router=router)

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="waiting-request", priority=UserPriority(), provider=provider_with_one_free_place, limit=QosLimit(1), router=router
        )

        # ASSERT
        assert result == ProviderReservation(provider=provider_with_one_free_place, request_id="waiting-request")
        assert await read_queue(router) == []

    async def test_reserve_should_keep_the_free_place_for_the_first_arrived_request_when_it_has_renewed_its_place(
        self, router_concurrency_limiter, router_waiting_queue
    ):
        # ARRANGE
        provider_with_one_free_place = provider(1, qos_limit=1)
        router = router_of(provider_with_one_free_place)
        await router_waiting_queue.join_queue(request_id="first-request", priority=UserPriority(), router=router)
        await router_waiting_queue.join_queue(request_id="second-request", priority=UserPriority(), router=router)
        await router_waiting_queue.join_queue(request_id="first-request", priority=UserPriority(), router=router)

        # ACT
        second_result = await router_concurrency_limiter.reserve(
            request_id="second-request", priority=UserPriority(), provider=provider_with_one_free_place, limit=QosLimit(1), router=router
        )
        first_result = await router_concurrency_limiter.reserve(
            request_id="first-request", priority=UserPriority(), provider=provider_with_one_free_place, limit=QosLimit(1), router=router
        )

        # ASSERT
        assert second_result == ProviderReservationRefused()
        assert first_result == ProviderReservation(provider=provider_with_one_free_place, request_id="first-request")

    async def test_reserve_should_let_a_request_through_when_the_free_places_of_every_provider_outnumber_the_requests_ahead(
        self, router_concurrency_limiter, router_waiting_queue
    ):
        # ARRANGE
        first_provider = provider(1, qos_limit=1)
        second_provider = provider(2, qos_limit=1)
        router = router_of(first_provider, second_provider)
        await router_waiting_queue.join_queue(request_id="waiting-request", priority=UserPriority(), router=router)

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="new-request", priority=UserPriority(), provider=second_provider, limit=QosLimit(1), router=router
        )

        # ASSERT
        assert result == ProviderReservation(provider=second_provider, request_id="new-request")

    async def test_reserve_should_keep_the_free_place_for_the_waiting_request_when_new_requests_arrive_concurrently(
        self, router_concurrency_limiter, router_waiting_queue
    ):
        # ARRANGE
        provider_with_one_free_place = provider(1, qos_limit=1)
        router = router_of(provider_with_one_free_place)
        await router_waiting_queue.join_queue(request_id="waiting-request", priority=UserPriority(), router=router)

        # ACT
        new_results = await asyncio.gather(
            *[
                router_concurrency_limiter.reserve(
                    request_id=f"new-request-{index}",
                    priority=UserPriority(),
                    provider=provider_with_one_free_place,
                    limit=QosLimit(1),
                    router=router,
                )
                for index in range(10)
            ]
        )
        waiting_result = await router_concurrency_limiter.reserve(
            request_id="waiting-request", priority=UserPriority(), provider=provider_with_one_free_place, limit=QosLimit(1), router=router
        )

        # ASSERT
        assert new_results == [ProviderReservationRefused()] * 10
        assert waiting_result == ProviderReservation(provider=provider_with_one_free_place, request_id="waiting-request")

    @pytest.mark.parametrize(
        ("waiting_request_priority", "new_request_priority", "expected_result_type"),
        [
            pytest.param(5, 4, ProviderReservation, id="higher_priority"),
            pytest.param(5, 5, ProviderReservationRefused, id="same_priority"),
            pytest.param(5, 6, ProviderReservationRefused, id="lower_priority"),
        ],
    )
    async def test_reserve_should_let_a_new_request_go_first_only_when_its_priority_is_higher_than_the_waiting_one(
        self, router_concurrency_limiter, router_waiting_queue, waiting_request_priority, new_request_priority, expected_result_type
    ):
        # ARRANGE
        provider_with_one_free_place = provider(1, qos_limit=1)
        router = router_of(provider_with_one_free_place)
        await router_waiting_queue.join_queue(request_id="waiting-request", priority=UserPriority(waiting_request_priority), router=router)

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="new-request",
            priority=UserPriority(new_request_priority),
            provider=provider_with_one_free_place,
            limit=QosLimit(1),
            router=router,
        )

        # ASSERT
        assert isinstance(result, expected_result_type)

    async def test_reserve_should_keep_the_free_place_for_the_highest_priority_when_it_joined_the_queue_last(
        self, router_concurrency_limiter, router_waiting_queue
    ):
        # ARRANGE
        provider_with_one_free_place = provider(1, qos_limit=1)
        router = router_of(provider_with_one_free_place)
        low, high = UserPriority(10), UserPriority(1)
        await router_waiting_queue.join_queue(request_id="low-priority-request", priority=low, router=router)
        await router_waiting_queue.join_queue(request_id="high-priority-request", priority=high, router=router)

        # ACT
        low_result = await router_concurrency_limiter.reserve(
            request_id="low-priority-request", priority=low, provider=provider_with_one_free_place, limit=QosLimit(1), router=router
        )
        high_result = await router_concurrency_limiter.reserve(
            request_id="high-priority-request", priority=high, provider=provider_with_one_free_place, limit=QosLimit(1), router=router
        )

        # ASSERT
        assert low_result == ProviderReservationRefused()
        assert high_result == ProviderReservation(provider=provider_with_one_free_place, request_id="high-priority-request")

    async def test_reserve_should_ignore_the_queue_of_another_router_when_requests_are_waiting_in_it(
        self, router_concurrency_limiter, router_waiting_queue
    ):
        # ARRANGE
        busy_router = RouterFactory(id=1, providers=[provider(1, qos_limit=1)])
        free_provider = provider(2, qos_limit=1)
        free_router = RouterFactory(id=2, providers=[free_provider])
        await router_waiting_queue.join_queue(request_id="waiting-request", priority=UserPriority(), router=busy_router)

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="new-request", priority=UserPriority(), provider=free_provider, limit=QosLimit(1), router=free_router
        )

        # ASSERT
        assert result == ProviderReservation(provider=free_provider, request_id="new-request")

    async def test_reserve_should_not_count_a_place_in_the_queue_that_was_not_renewed(
        self, router_concurrency_limiter, router_waiting_queue, redis_client, read_queue
    ):
        # ARRANGE
        provider_with_one_free_place = provider(1, qos_limit=1)
        router = router_of(provider_with_one_free_place)
        await router_waiting_queue.join_queue(request_id="lost-request", priority=UserPriority(), router=router)
        expiry_key = router_waiting_queue.expiry_key(router.id)
        await redis_client.zadd(expiry_key, {"lost-request": 0})

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="new-request", priority=UserPriority(), provider=provider_with_one_free_place, limit=QosLimit(1), router=router
        )

        # ASSERT
        assert result == ProviderReservation(provider=provider_with_one_free_place, request_id="new-request")
        assert await read_queue(router) == []

    async def test_reserve_should_ignore_the_queue_when_no_limit_is_given(self, router_concurrency_limiter, router_waiting_queue):
        # ARRANGE
        provider_with_one_free_place = provider(1, qos_limit=1)
        router = router_of(provider_with_one_free_place)
        await router_waiting_queue.join_queue(request_id="waiting-request", priority=UserPriority(), router=router)

        # ACT
        result = await router_concurrency_limiter.reserve(
            request_id="new-request", priority=UserPriority(), provider=provider_with_one_free_place, limit=QosLimit(None), router=router
        )

        # ASSERT
        assert result == ProviderReservation(provider=provider_with_one_free_place, request_id="new-request")

    async def test_leave_queue_should_let_the_next_request_reserve_when_the_request_ahead_leaves(
        self, router_concurrency_limiter, router_waiting_queue, read_queue
    ):
        # ARRANGE
        provider_with_one_free_place = provider(1, qos_limit=1)
        router = router_of(provider_with_one_free_place)
        await router_waiting_queue.join_queue(request_id="leaving-request", priority=UserPriority(), router=router)
        await router_waiting_queue.join_queue(request_id="next-request", priority=UserPriority(), router=router)

        # ACT
        await router_waiting_queue.leave_queue(request_id="leaving-request", router=router)
        result = await router_concurrency_limiter.reserve(
            request_id="next-request", priority=UserPriority(), provider=provider_with_one_free_place, limit=QosLimit(1), router=router
        )

        # ASSERT
        assert result == ProviderReservation(provider=provider_with_one_free_place, request_id="next-request")
        assert await read_queue(router) == []


@pytest_asyncio.fixture
async def create_limiter_denied(create_redis_user_url):
    clients: list[redis.Redis] = []

    async def create_limiter_denied(command: str) -> RedisRouterConcurrencyLimiter:
        client = redis.Redis.from_url(await create_redis_user_url(denied_command=command))
        clients.append(client)
        return RedisRouterConcurrencyLimiter(redis_client=client)

    yield create_limiter_denied

    for client in clients:
        await client.aclose()


@pytest.mark.asyncio(loop_scope="session")
class TestRedisPermissions:
    async def test_check_permissions_should_return_nothing_and_leave_no_reservation_when_every_command_is_allowed(
        self, router_concurrency_limiter, redis_client
    ):
        # ACT
        result = await router_concurrency_limiter.check_permissions()

        # ASSERT
        assert result is None
        assert [key async for key in redis_client.scan_iter(match=f"{RedisRouterConcurrencyLimiter.PERMISSION_CHECK_KEY_PREFIX}:*")] == []
        assert [key async for key in redis_client.scan_iter(match=f"{RedisRouterWaitingQueue.QUEUE_KEY_PREFIX}:permission-check:*")] == []

    @pytest.mark.parametrize(
        "denied_command", ["time", "zadd", "zcount", "zrem", "zcard", "zremrangebyscore", "zrangebyscore", "zrank", "evalsha", "script|load"]
    )
    async def test_check_permissions_should_name_the_command_when_the_redis_user_is_denied_one(self, create_limiter_denied, denied_command):
        # ARRANGE
        limiter = await create_limiter_denied(command=denied_command)

        # ACT
        result = await limiter.check_permissions()

        # ASSERT
        assert isinstance(result, RedisCommandDeniedError)
        assert f"'{denied_command}'" in result.reason

    async def test_check_permissions_should_return_an_error_when_the_redis_user_is_denied_the_queue_keys(self, create_redis_user_url):
        # ARRANGE
        client = redis.Redis.from_url(await create_redis_user_url(key_pattern=f"{RedisRouterConcurrencyLimiter.LOAD_KEY_PREFIX}:*"))
        limiter = RedisRouterConcurrencyLimiter(redis_client=client)

        # ACT
        result = await limiter.check_permissions()
        await client.aclose()

        # ASSERT
        assert isinstance(result, RedisCommandDeniedError)

    @pytest.mark.parametrize("denied_command", ["time", "evalsha"])
    async def test_reserve_should_log_an_error_on_every_request_when_the_redis_user_is_denied_a_command(
        self, create_limiter_denied, caplog, denied_command
    ):
        # ARRANGE
        limiter = await create_limiter_denied(command=denied_command)

        # ACT
        with caplog.at_level(logging.INFO, logger="api.infrastructure.redis"):
            results = [
                await limiter.reserve(
                    request_id=f"request-{index}", priority=UserPriority(), provider=provider(1), limit=QosLimit(1), router=router_of(provider(1))
                )
                for index in range(2)
            ]

        # ASSERT
        assert results == [ProviderLimitsCannotBeEnforced(), ProviderLimitsCannotBeEnforced()]
        assert [record.levelno for record in caplog.records] == [logging.ERROR, logging.ERROR]
        for record in caplog.records:
            assert "not allowed to run a command the provider limits need" in record.getMessage()
            assert f"'{denied_command}'" in record.getMessage()

    @pytest.mark.parametrize("denied_command", ["time", "zcount"])
    async def test_read_loads_should_report_that_limits_cannot_be_enforced_without_an_outage_when_the_redis_user_is_denied_a_command(
        self, create_limiter_denied, caplog, denied_command
    ):
        # ARRANGE
        limiter = await create_limiter_denied(command=denied_command)

        # ACT
        with caplog.at_level(logging.INFO, logger="api.infrastructure.redis"):
            result = await limiter.read_loads(providers=[provider(1)])

        # ASSERT
        assert result == ProviderLimitsCannotBeEnforced()
        assert [record.levelno for record in caplog.records] == [logging.ERROR]
        assert "not allowed to run a command the provider limits need" in caplog.records[0].getMessage()
        assert f"'{denied_command}'" in caplog.records[0].getMessage()
