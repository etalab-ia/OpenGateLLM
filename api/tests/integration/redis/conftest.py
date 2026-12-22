import asyncio
from collections.abc import AsyncGenerator
from contextlib import asynccontextmanager

import anyio
import pytest

from api.domain.router.entities import Router
from api.infrastructure.redis import RedisRouterWaitingQueue
from api.infrastructure.redis._redisoutagerecorder import RedisOutageRecorder

# Turns of the event loop: enough to cut a request while it sends a command, while it waits for the reply, and after its end.
# How many turns a request takes depends on how fast Redis replies.
DISCONNECT_MOMENTS = 60


@pytest.fixture(autouse=True)
def reset_redis_outage_state(monkeypatch):
    monkeypatch.setattr(RedisOutageRecorder, "_redis_is_unreachable", False)
    monkeypatch.setattr(RedisOutageRecorder, "_requests_forwarded_without_applying_qos", 0)


@pytest.fixture
def router_waiting_queue(redis_client):
    return RedisRouterWaitingQueue(redis_client=redis_client)


@pytest.fixture
def read_queue(router_waiting_queue, redis_client):
    async def read_queue(router: Router) -> list[str]:
        order_key = router_waiting_queue.order_key(router.id)
        return [request_id.decode() for request_id in await redis_client.zrange(order_key, 0, -1)]

    return read_queue


@pytest.fixture(params=range(DISCONNECT_MOMENTS), ids=lambda turns: f"after_{turns}_turns")
def client_disconnecting(request):
    """Cancel the request run in this context after a few turns of the event loop, as `cancel_on_disconnect` does.

    A test that uses it runs once per moment.
    """

    @asynccontextmanager
    async def client_disconnecting() -> AsyncGenerator[None]:
        with anyio.CancelScope() as request_scope:
            disconnection = asyncio.create_task(_cancel_after(turns=request.param, scope=request_scope))
            yield
        await disconnection

    return client_disconnecting


async def _cancel_after(turns: int, scope: anyio.CancelScope) -> None:
    for _ in range(turns):
        await asyncio.sleep(0)
    scope.cancel()
