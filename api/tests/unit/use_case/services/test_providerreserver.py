import asyncio
import random
import time
from unittest.mock import ANY, call, create_autospec
from uuid import uuid4

import pytest

from api.domain.provider.entities import ProviderLoads, QosLimit
from api.domain.provider.errors import NoAvailableProviderError
from api.domain.router import (
    ProviderLimitsCannotBeEnforced,
    ProviderReservation,
    ProviderReservationRefused,
    RouterConcurrencyLimiter,
    RouterWaitingQueue,
)
from api.domain.user.entities import UserPriority
from api.tests.unit.use_case.factories import ProviderFactory, RouterFactory
from api.use_cases.services import ProviderReserver

REQUEST_ID = uuid4().hex
PRIORITY = UserPriority(2)


@pytest.fixture
def mock_random_generator():
    random_generator = create_autospec(random.Random, instance=True, spec_set=True)
    random_generator.sample.side_effect = lambda population, k: list(population)[:k]
    random_generator.random.return_value = 0.5
    random_generator.choice.side_effect = lambda candidates: candidates[0]
    random_generator.randint.side_effect = lambda low, high: low
    return random_generator


@pytest.fixture
def mock_monotonic_clock():
    monotonic_clock = create_autospec(time.monotonic, spec_set=True)
    monotonic_clock.return_value = 0.0
    return monotonic_clock


@pytest.fixture
def provider_reserver(mock_random_generator, mock_monotonic_clock) -> ProviderReserver:
    mock_router_waiting_queue = create_autospec(RouterWaitingQueue, instance=True, spec_set=True)

    def wait(seconds):
        mock_monotonic_clock.return_value += seconds

    mock_router_waiting_queue.wait_before_retrying.side_effect = wait
    return ProviderReserver(
        router_concurrency_limiter=create_autospec(RouterConcurrencyLimiter, instance=True, spec_set=True),
        router_waiting_queue=mock_router_waiting_queue,
        random_generator=mock_random_generator,
        monotonic_clock=mock_monotonic_clock,
    )


class TestReserve:
    @pytest.mark.asyncio
    async def test_should_try_the_next_provider_when_one_refuses(self, provider_reserver):
        # Arrange
        full_provider = ProviderFactory(id=1, qos_limit=10)
        available_provider = ProviderFactory(id=2, qos_limit=10)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 0, 2: 1})
        provider_reserver.router_concurrency_limiter.reserve.side_effect = [
            ProviderReservationRefused(),
            ProviderReservation(provider=available_provider, request_id=REQUEST_ID),
        ]

        # Act
        result = await provider_reserver.reserve(
            router=RouterFactory(providers=[available_provider, full_provider], qos_max_wait_seconds=None),
            request_id=REQUEST_ID,
            priority=PRIORITY,
        )

        # Assert
        assert result == ProviderReservation(provider=available_provider, request_id=REQUEST_ID)
        tried_providers = [
            reservation_attempt.kwargs["provider"] for reservation_attempt in provider_reserver.router_concurrency_limiter.reserve.await_args_list
        ]
        assert tried_providers == [full_provider, available_provider]

    @pytest.mark.asyncio
    async def test_should_not_try_a_provider_when_it_is_closed(self, provider_reserver):
        # Arrange
        closed_provider = ProviderFactory(id=1, qos_limit=0)
        open_provider = ProviderFactory(id=2, qos_limit=10)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={2: 0})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=open_provider, request_id=REQUEST_ID)

        # Act
        await provider_reserver.reserve(
            router=RouterFactory(providers=[closed_provider, open_provider], qos_max_wait_seconds=None), request_id=REQUEST_ID, priority=PRIORITY
        )

        # Assert
        provider_reserver.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=REQUEST_ID, priority=PRIORITY, provider=open_provider, limit=QosLimit(None), router=ANY
        )

    @pytest.mark.asyncio
    async def test_should_not_enforce_the_provider_limit_when_the_router_has_no_max_wait(self, provider_reserver):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 0})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=provider_with_limit, request_id=REQUEST_ID)

        # Act
        await provider_reserver.reserve(
            router=RouterFactory(providers=[provider_with_limit], qos_max_wait_seconds=None), request_id=REQUEST_ID, priority=PRIORITY
        )

        # Assert
        provider_reserver.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=REQUEST_ID, priority=PRIORITY, provider=provider_with_limit, limit=QosLimit(None), router=ANY
        )

    @pytest.mark.asyncio
    async def test_should_try_the_provider_with_the_lowest_load_rate_first_when_every_provider_has_a_limit(self, provider_reserver):
        # Arrange
        idle_provider = ProviderFactory(id=1, qos_limit=10)
        busy_provider = ProviderFactory(id=2, qos_limit=10)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 0, 2: 5})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=idle_provider, request_id=REQUEST_ID)

        # Act
        await provider_reserver.reserve(
            router=RouterFactory(providers=[idle_provider, busy_provider], qos_max_wait_seconds=None), request_id=REQUEST_ID, priority=PRIORITY
        )

        # Assert
        provider_reserver.router_concurrency_limiter.read_loads.assert_awaited_once_with(providers=[idle_provider, busy_provider])
        provider_reserver.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=REQUEST_ID, priority=PRIORITY, provider=idle_provider, limit=QosLimit(None), router=ANY
        )

    @pytest.mark.asyncio
    async def test_should_shuffle_the_providers_without_reading_their_loads_when_a_provider_has_no_limit(self, provider_reserver):
        # Arrange
        provider_without_limit = ProviderFactory(id=1, qos_limit=None)
        provider_with_limit = ProviderFactory(id=2, qos_limit=10)
        provider_reserver.random_generator.sample.side_effect = lambda population, k: list(reversed(population))[:k]
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=provider_with_limit, request_id=REQUEST_ID)

        # Act
        await provider_reserver.reserve(
            router=RouterFactory(providers=[provider_without_limit, provider_with_limit], qos_max_wait_seconds=None),
            request_id=REQUEST_ID,
            priority=PRIORITY,
        )

        # Assert
        provider_reserver.random_generator.sample.assert_called_once_with([provider_without_limit, provider_with_limit], k=2)
        provider_reserver.router_concurrency_limiter.read_loads.assert_not_awaited()
        provider_reserver.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=REQUEST_ID, priority=PRIORITY, provider=provider_with_limit, limit=QosLimit(None), router=ANY
        )

    @pytest.mark.asyncio
    async def test_should_forward_to_a_provider_without_reserving_it_when_it_has_no_limit(self, provider_reserver):
        # Arrange
        provider_without_limit = ProviderFactory(id=1, qos_limit=None)

        # Act
        result = await provider_reserver.reserve(
            router=RouterFactory(providers=[provider_without_limit], qos_max_wait_seconds=3), request_id=REQUEST_ID, priority=PRIORITY
        )

        # Assert
        assert result == ProviderReservation(provider=provider_without_limit, request_id=REQUEST_ID)
        provider_reserver.router_concurrency_limiter.reserve.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_forward_to_a_random_open_provider_when_the_reservation_cannot_be_checked(self, provider_reserver):
        # Arrange
        closed_provider = ProviderFactory(id=1, qos_limit=0)
        open_provider = ProviderFactory(id=2, qos_limit=10)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={2: 0})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderLimitsCannotBeEnforced()

        # Act
        result = await provider_reserver.reserve(
            router=RouterFactory(providers=[closed_provider, open_provider], qos_max_wait_seconds=3), request_id=REQUEST_ID, priority=PRIORITY
        )

        # Assert
        assert result == ProviderReservation(provider=open_provider, request_id=REQUEST_ID)
        provider_reserver.random_generator.choice.assert_called_once_with([open_provider])
        provider_reserver.router_concurrency_limiter.reserve.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_should_forward_without_trying_to_reserve_when_the_loads_cannot_be_read(self, provider_reserver):
        # Arrange
        open_provider = ProviderFactory(id=1, qos_limit=10)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLimitsCannotBeEnforced()

        # Act
        result = await provider_reserver.reserve(
            router=RouterFactory(providers=[open_provider], qos_max_wait_seconds=None), request_id=REQUEST_ID, priority=PRIORITY
        )

        # Assert
        assert result == ProviderReservation(provider=open_provider, request_id=REQUEST_ID)
        provider_reserver.router_concurrency_limiter.reserve.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_refuse_at_once_without_retrying_when_every_provider_is_closed(self, provider_reserver):
        # Arrange
        router = RouterFactory(providers=[ProviderFactory(id=1, qos_limit=0)], qos_max_wait_seconds=3)

        # Act
        result = await provider_reserver.reserve(router=router, request_id=REQUEST_ID, priority=PRIORITY)

        # Assert
        assert result == NoAvailableProviderError(router_id=router.id, retry_after=3)
        provider_reserver.router_waiting_queue.wait_before_retrying.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_reserve_without_joining_the_queue_when_a_provider_is_free_at_once(self, provider_reserver):
        # Arrange
        free_provider = ProviderFactory(id=1, qos_limit=10)
        router = RouterFactory(providers=[free_provider], qos_max_wait_seconds=3)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 0})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=free_provider, request_id=REQUEST_ID)

        # Act
        await provider_reserver.reserve(router=router, request_id=REQUEST_ID, priority=PRIORITY)

        # Assert
        provider_reserver.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=REQUEST_ID, priority=PRIORITY, provider=free_provider, limit=QosLimit(10), router=router
        )
        provider_reserver.router_waiting_queue.join_queue.assert_not_awaited()
        provider_reserver.router_waiting_queue.leave_queue.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_join_the_queue_after_each_refusal_and_leave_it_when_a_provider_is_reserved(self, provider_reserver):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        router = RouterFactory(providers=[provider_with_limit], qos_max_wait_seconds=3)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        provider_reserver.router_concurrency_limiter.reserve.side_effect = [
            ProviderReservationRefused(),
            ProviderReservationRefused(),
            ProviderReservation(provider=provider_with_limit, request_id=REQUEST_ID),
        ]

        # Act
        result = await provider_reserver.reserve(router=router, request_id=REQUEST_ID, priority=PRIORITY)

        # Assert
        assert result == ProviderReservation(provider=provider_with_limit, request_id=REQUEST_ID)
        expected_attempt = call(request_id=REQUEST_ID, priority=PRIORITY, provider=provider_with_limit, limit=QosLimit(1), router=router)
        assert provider_reserver.router_concurrency_limiter.reserve.await_args_list == [expected_attempt] * 3
        assert (
            provider_reserver.router_waiting_queue.join_queue.await_args_list == [call(request_id=REQUEST_ID, priority=PRIORITY, router=router)] * 2
        )
        assert provider_reserver.router_waiting_queue.wait_before_retrying.await_args_list == [call(seconds=0.5)] * 2
        provider_reserver.router_waiting_queue.leave_queue.assert_awaited_once_with(request_id=REQUEST_ID, router=router)

    @pytest.mark.asyncio
    async def test_should_refuse_and_leave_the_queue_when_the_deadline_is_reached(self, provider_reserver, mock_random_generator):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        router = RouterFactory(providers=[provider_with_limit], qos_max_wait_seconds=2)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()

        # Act
        result = await provider_reserver.reserve(router=router, request_id=REQUEST_ID, priority=PRIORITY)

        # Assert
        assert result == NoAvailableProviderError(router_id=router.id, retry_after=2)
        mock_random_generator.randint.assert_called_once_with(2, 4)
        assert provider_reserver.router_concurrency_limiter.reserve.await_count == 5
        provider_reserver.router_waiting_queue.leave_queue.assert_awaited_once_with(request_id=REQUEST_ID, router=router)

    @pytest.mark.asyncio
    async def test_should_make_the_last_attempt_at_the_deadline_when_the_wait_is_not_a_multiple_of_the_retry_delay(self, provider_reserver):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        router = RouterFactory(providers=[provider_with_limit], qos_max_wait_seconds=1.2)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()

        # Act
        await provider_reserver.reserve(router=router, request_id=REQUEST_ID, priority=PRIORITY)

        # Assert
        assert provider_reserver.router_waiting_queue.wait_before_retrying.await_args_list == [
            call(seconds=0.5),
            call(seconds=0.5),
            call(seconds=pytest.approx(0.2)),
        ]

    @pytest.mark.asyncio
    async def test_should_count_the_duration_of_the_attempts_in_the_wait_when_they_are_slow(self, provider_reserver, mock_monotonic_clock):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        router = RouterFactory(providers=[provider_with_limit], qos_max_wait_seconds=2)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()
        mock_monotonic_clock.side_effect = [0.0, 1.0, 2.5]  # each attempt takes 1 s

        # Act
        result = await provider_reserver.reserve(router=router, request_id=REQUEST_ID, priority=PRIORITY)

        # Assert
        assert isinstance(result, NoAvailableProviderError)
        assert provider_reserver.router_concurrency_limiter.reserve.await_count == 2

    @pytest.mark.asyncio
    async def test_should_leave_the_queue_when_the_request_is_cancelled_while_waiting(self, provider_reserver):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        router = RouterFactory(providers=[provider_with_limit], qos_max_wait_seconds=3)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()
        provider_reserver.router_waiting_queue.wait_before_retrying.side_effect = asyncio.CancelledError()

        # Act
        with pytest.raises(asyncio.CancelledError):
            await provider_reserver.reserve(router=router, request_id=REQUEST_ID, priority=PRIORITY)

        # Assert
        provider_reserver.router_waiting_queue.leave_queue.assert_awaited_once_with(request_id=REQUEST_ID, router=router)

    @pytest.mark.asyncio
    async def test_should_leave_the_queue_when_the_request_is_cancelled_while_joining_it(self, provider_reserver):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        router = RouterFactory(providers=[provider_with_limit], qos_max_wait_seconds=3)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()
        provider_reserver.router_waiting_queue.join_queue.side_effect = asyncio.CancelledError()

        # Act
        with pytest.raises(asyncio.CancelledError):
            await provider_reserver.reserve(router=router, request_id=REQUEST_ID, priority=PRIORITY)

        # Assert
        provider_reserver.router_waiting_queue.leave_queue.assert_awaited_once_with(request_id=REQUEST_ID, router=router)

    @pytest.mark.asyncio
    async def test_should_refuse_without_joining_the_queue_when_the_router_rejects_at_once(self, provider_reserver, mock_random_generator):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        router = RouterFactory(providers=[provider_with_limit], qos_max_wait_seconds=0)
        provider_reserver.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        provider_reserver.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()

        # Act
        result = await provider_reserver.reserve(router=router, request_id=REQUEST_ID, priority=PRIORITY)

        # Assert
        assert result == NoAvailableProviderError(router_id=router.id, retry_after=1)
        mock_random_generator.randint.assert_called_once_with(1, 2)
        provider_reserver.router_waiting_queue.join_queue.assert_not_awaited()
        provider_reserver.router_waiting_queue.leave_queue.assert_not_awaited()


class TestRelease:
    @pytest.mark.asyncio
    async def test_should_release_the_reservation_on_the_limiter(self, provider_reserver):
        # Arrange
        reservation = ProviderReservation(provider=ProviderFactory(id=1, qos_limit=1), request_id=REQUEST_ID)

        # Act
        await provider_reserver.release(reservation=reservation)

        # Assert
        provider_reserver.router_concurrency_limiter.release.assert_awaited_once_with(reservation=reservation)
