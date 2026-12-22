import asyncio
import logging
from unittest.mock import AsyncMock

import pytest
import redis.asyncio as redis
from redis.exceptions import RedisError

from api.domain.user.entities import UserPriority
from api.infrastructure.redis import RedisCommandDeniedError, RedisRouterWaitingQueue
from api.tests.unit.use_case.factories import RouterFactory


@pytest.mark.asyncio(loop_scope="session")
class TestRedisRouterWaitingQueue:
    async def test_join_queue_should_keep_the_place_of_a_request_when_it_joins_again(self, router_waiting_queue, read_queue):
        # ARRANGE
        router = RouterFactory(id=1)
        await router_waiting_queue.join_queue(request_id="request-1", priority=UserPriority(), router=router)
        await router_waiting_queue.join_queue(request_id="request-2", priority=UserPriority(), router=router)

        # ACT
        await router_waiting_queue.join_queue(request_id="request-1", priority=UserPriority(), router=router)

        # ASSERT
        assert await read_queue(router) == ["request-1", "request-2"]

    async def test_join_queue_should_order_by_priority_then_by_arrival_when_several_requests_wait(self, router_waiting_queue, read_queue):
        # ARRANGE
        router = RouterFactory(id=1)

        # ACT
        await router_waiting_queue.join_queue(request_id="lowest", priority=UserPriority(10), router=router)
        await router_waiting_queue.join_queue(request_id="default-first", priority=UserPriority(5), router=router)
        await asyncio.sleep(0.002)  # places taken in the same millisecond are not ordered by arrival
        await router_waiting_queue.join_queue(request_id="default-second", priority=UserPriority(5), router=router)
        await router_waiting_queue.join_queue(request_id="highest", priority=UserPriority(1), router=router)

        # ASSERT
        assert await read_queue(router) == ["highest", "default-first", "default-second", "lowest"]

    async def test_leave_queue_should_remove_only_the_request_that_leaves_when_others_are_waiting(
        self, router_waiting_queue, read_queue, redis_client
    ):
        # ARRANGE
        router = RouterFactory(id=1)
        await router_waiting_queue.join_queue(request_id="leaving-request", priority=UserPriority(), router=router)
        await router_waiting_queue.join_queue(request_id="next-request", priority=UserPriority(), router=router)

        # ACT
        await router_waiting_queue.leave_queue(request_id="leaving-request", router=router)

        # ASSERT
        assert await read_queue(router) == ["next-request"]
        assert await redis_client.zrange(router_waiting_queue.expiry_key(router.id), 0, -1) == [b"next-request"]

    async def test_leave_queue_should_remove_the_place_when_the_client_disconnects_at_any_moment(
        self, router_waiting_queue, read_queue, client_disconnecting
    ):
        # ARRANGE
        router = RouterFactory(id=1)

        # ACT
        async with client_disconnecting():
            try:
                await router_waiting_queue.join_queue(request_id="request-1", priority=UserPriority(), router=router)
            finally:
                await router_waiting_queue.leave_queue(request_id="request-1", router=router)

        # ASSERT
        assert await read_queue(router) == []

    async def test_join_queue_should_log_a_warning_without_raising_when_redis_is_unreachable(self, router_waiting_queue, monkeypatch, caplog):
        # ARRANGE
        monkeypatch.setattr(router_waiting_queue, "_join_queue_script", AsyncMock(side_effect=RedisError("unavailable")))

        # ACT
        with caplog.at_level(logging.WARNING, logger="api.infrastructure.redis"):
            await router_waiting_queue.join_queue(request_id="request-1", priority=UserPriority(), router=RouterFactory(id=1))

        # ASSERT
        assert [(record.levelno, record.getMessage()) for record in caplog.records] == [(logging.WARNING, "Failed to queue request request-1.")]

    async def test_check_permissions_should_leave_no_place_in_redis_when_every_command_is_allowed(self, router_waiting_queue, redis_client):
        # ACT
        result = await router_waiting_queue.check_permissions()

        # ASSERT
        assert result is None
        assert [key async for key in redis_client.scan_iter(match=f"{RedisRouterWaitingQueue.QUEUE_KEY_PREFIX}:*")] == []

    async def test_check_permissions_should_return_an_error_when_the_redis_user_is_denied_the_queue_keys(self, create_redis_user_url):
        # ARRANGE
        client = redis.Redis.from_url(await create_redis_user_url(key_pattern="ogl_qos:load:*"))

        # ACT
        result = await RedisRouterWaitingQueue(redis_client=client).check_permissions()
        await client.aclose()

        # ASSERT
        assert isinstance(result, RedisCommandDeniedError)
