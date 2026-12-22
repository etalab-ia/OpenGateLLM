import asyncio
import logging
from pathlib import Path
from uuid import uuid4

import anyio
from redis.asyncio import Redis as AsyncRedis
from redis.exceptions import RedisError

from api.domain.provider.entities import Provider, ProviderLoads, QosLimit
from api.domain.router._routerconcurrencylimiter import (
    ProviderLimitsCannotBeEnforced,
    ProviderReservation,
    ProviderReservationRefused,
    RouterConcurrencyLimiter,
)
from api.domain.router.entities import Router
from api.domain.user.entities import UserPriority

from ._redisoutagerecorder import RedisCommandDeniedError, RedisOutageRecorder
from ._redisrouterwaitingqueue import RedisRouterWaitingQueue

logger = logging.getLogger(__name__)

# Each provider has a sorted set holding one entry per request in progress. The entry's score is the time (in ms) after
# which it counts as abandoned, so a worker that dies without releasing its place frees it once that time has passed.
#
# Reading the queue of the router (see RedisRouterWaitingQueue), counting the loads and writing the reservation run as
# one script, so two requests cannot both take the last place, and a request cannot take a place a request ahead of it
# in the queue is entitled to.
TRY_RESERVE_SCRIPT = (Path(__file__).parent / "scripts" / "try_reserve.lua").read_text()


class RedisRouterConcurrencyLimiter(RouterConcurrencyLimiter):
    LOAD_KEY_PREFIX = "ogl_qos:load"
    PERMISSION_CHECK_KEY_PREFIX = f"{LOAD_KEY_PREFIX}:permission-check"
    RESERVATION_TTL_MILLISECONDS = 30_000
    HEARTBEAT_INTERVAL_SECONDS = 10.0
    NO_LIMIT = -1

    def __init__(self, redis_client: AsyncRedis):
        self.redis_client = redis_client
        self._waiting_queue = RedisRouterWaitingQueue(redis_client=redis_client)
        self._try_reserve_script = redis_client.register_script(TRY_RESERVE_SCRIPT)
        self._heartbeats: dict[str, asyncio.Task] = {}

    async def check_permissions(self) -> RedisCommandDeniedError | None:
        match await self._waiting_queue.check_permissions():
            case RedisCommandDeniedError() as error:
                return error

        check_id = uuid4().hex
        load_key = f"{self.PERMISSION_CHECK_KEY_PREFIX}:{check_id}"
        queue_key = self._waiting_queue.queue_key(f"permission-check:{check_id}")
        queue_expiry_key = self._waiting_queue.expiry_key(f"permission-check:{check_id}")
        request_id = "permission-check"
        try:
            await self.redis_client.script_load(TRY_RESERVE_SCRIPT)
            await self._try_reserve_script(
                keys=[load_key, queue_key, queue_expiry_key, load_key],
                args=[request_id, self._waiting_queue.priority_score(UserPriority()), 1, self.RESERVATION_TTL_MILLISECONDS, 1],
                client=self.redis_client,
            )
            await self.redis_client.zcount(load_key, "-inf", "+inf")
            await self.redis_client.zrem(load_key, request_id)
        except RedisError as error:
            if RedisOutageRecorder.is_refused_by_acl(error):
                return RedisCommandDeniedError(reason=str(error))
            raise

        return None

    async def read_loads(self, providers: list[Provider]) -> ProviderLoads | ProviderLimitsCannotBeEnforced:
        try:
            now_ms = self._milliseconds(await self.redis_client.time())
            pipeline = self.redis_client.pipeline(transaction=False)
            for provider in providers:
                pipeline.zcount(self._load_key(provider.id), f"({now_ms}", "+inf")
            loads = await pipeline.execute()
        except RedisError as error:
            RedisOutageRecorder.record_error(error)
            return ProviderLimitsCannotBeEnforced()

        RedisOutageRecorder.record_recovery()
        return ProviderLoads(load_by_provider_id={provider.id: int(load) for provider, load in zip(providers, loads)})

    async def reserve(
        self, request_id: str, priority: UserPriority, provider: Provider, limit: QosLimit, router: Router
    ) -> ProviderReservation | ProviderReservationRefused | ProviderLimitsCannotBeEnforced:
        try:
            # shielded: cancelled before the reply, the request would not know that it holds a place, nor release it
            with anyio.CancelScope(shield=True):
                reserved = await self._try_reserve(request_id=request_id, priority=priority, provider=provider, limit=limit, router=router)
        except RedisError as error:
            RedisOutageRecorder.record_error(error)
            return ProviderLimitsCannotBeEnforced()

        RedisOutageRecorder.record_recovery()
        if not reserved:
            return ProviderReservationRefused()

        self._heartbeats[request_id] = asyncio.create_task(
            self._heartbeat(key=self._load_key(provider.id), request_id=request_id), name=f"reservation-heartbeat-{request_id}"
        )
        return ProviderReservation(provider=provider, request_id=request_id)

    async def _try_reserve(self, request_id: str, priority: UserPriority, provider: Provider, limit: QosLimit, router: Router) -> bool:
        limited_providers = router.limited_open_providers
        provider_key = self._load_key(provider.id)
        queue_key = self._waiting_queue.queue_key(router.id)
        queue_expiry_key = self._waiting_queue.expiry_key(router.id)
        limited_provider_keys = [self._load_key(router_provider.id) for router_provider in limited_providers]
        priority_score = self._waiting_queue.priority_score(priority)
        provider_limit = self.NO_LIMIT if limit.is_unlimited else limit.max_concurrent_requests
        limited_provider_limits = [router_provider.qos_limit.max_concurrent_requests for router_provider in limited_providers]
        reserved = await self._try_reserve_script(
            keys=[provider_key, queue_key, queue_expiry_key, *limited_provider_keys],
            args=[request_id, priority_score, provider_limit, self.RESERVATION_TTL_MILLISECONDS, *limited_provider_limits],
            client=self.redis_client,
        )
        return bool(reserved)

    async def _heartbeat(self, key: str, request_id: str) -> None:
        while True:
            await asyncio.sleep(self.HEARTBEAT_INTERVAL_SECONDS)
            try:
                now_ms = self._milliseconds(await self.redis_client.time())
                await self.redis_client.zadd(key, {request_id: now_ms + self.RESERVATION_TTL_MILLISECONDS}, xx=True)
            except RedisError:
                level = RedisOutageRecorder.level_unless_unreachable(logging.WARNING)
                logger.log(level, "Failed to renew the provider reservation of request %s.", request_id)

    async def release(self, reservation: ProviderReservation) -> None:
        heartbeat = self._heartbeats.pop(reservation.request_id, None)
        if heartbeat is None:
            return

        heartbeat.cancel()

        try:
            # shielded: when the request is cancelled, this may have to open a Redis connection before it sends its command.
            # Await nothing before it: that await would be cancelled, and the place kept
            with anyio.CancelScope(shield=True):
                await self.redis_client.zrem(self._load_key(reservation.provider.id), reservation.request_id)
        except RedisError:
            level = RedisOutageRecorder.level_unless_unreachable(logging.ERROR)
            logger.log(level, "Failed to release the provider reservation of request %s.", reservation.request_id, exc_info=True)

        await asyncio.wait([heartbeat])

    @classmethod
    def _load_key(cls, provider_id: int) -> str:
        return f"{cls.LOAD_KEY_PREFIX}:{provider_id}"

    @staticmethod
    def _milliseconds(redis_time: tuple[int, int]) -> int:
        seconds, microseconds = redis_time
        return seconds * 1000 + microseconds // 1000
