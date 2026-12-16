import pytest

from api.domain.router.entities import Router
from api.infrastructure.redis import RedisRouterWaitingQueue
from api.infrastructure.redis._redisoutagerecorder import RedisOutageRecorder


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
