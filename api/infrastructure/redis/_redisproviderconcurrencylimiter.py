import asyncio
from dataclasses import dataclass
import logging
from pathlib import Path
from typing import ClassVar
from uuid import uuid4

from redis.asyncio import Redis as AsyncRedis
from redis.exceptions import NoPermissionError, RedisError

from api.domain.provider._providerconcurrencylimiter import (
    ProviderConcurrencyLimiter,
    ProviderLimitsCannotBeEnforced,
    ProviderReservation,
    ProviderReservationRefused,
)
from api.domain.provider.entities import Provider, ProviderLoads, QosLimit
from api.domain.router.entities import Router

logger = logging.getLogger(__name__)

# Each provider has a sorted set holding one entry per request in progress. The entry's score is the time (in ms) after
# which it counts as abandoned, so a worker that dies without releasing its place frees it once that time has passed.
#
# Each router has a queue of the requests waiting for its providers: one sorted set scored by arrival time (in ms), for
# the order, and one scored by the time after which the entry counts as abandoned, for the expiry.
#
# Reading the queue, counting the loads and writing the reservation run as one script, so two requests cannot both take
# the last place, and a request cannot take a place a request ahead of it in the queue is entitled to.
SCRIPTS_DIRECTORY = Path(__file__).parent / "scripts"
TRY_RESERVE_SCRIPT = (SCRIPTS_DIRECTORY / "try_reserve.lua").read_text()
JOIN_QUEUE_SCRIPT = (SCRIPTS_DIRECTORY / "join_queue.lua").read_text()


@dataclass
class RedisCommandDeniedError:
    reason: str

    @property
    def message(self) -> str:
        return f"The Redis user is not allowed to run a command the provider limits need: {self.reason}"


class RedisProviderConcurrencyLimiter(ProviderConcurrencyLimiter):
    LOAD_KEY_PREFIX = "ogl_qos:load"
    QUEUE_KEY_PREFIX = "ogl_qos:queue"
    PERMISSION_CHECK_KEY_PREFIX = f"{LOAD_KEY_PREFIX}:permission-check"
    RESERVATION_TTL_MILLISECONDS = 30_000
    QUEUE_PLACE_TTL_MILLISECONDS = 5_000
    HEARTBEAT_INTERVAL_SECONDS = 10.0
    NO_LIMIT = -1

    _redis_is_unreachable: ClassVar[bool] = False
    _requests_forwarded_without_applying_qos: ClassVar[int] = 0

    def __init__(self, redis_client: AsyncRedis):
        self.redis_client = redis_client
        self._try_reserve_script = redis_client.register_script(TRY_RESERVE_SCRIPT)
        self._join_queue_script = redis_client.register_script(JOIN_QUEUE_SCRIPT)
        self._heartbeats: dict[str, asyncio.Task] = {}

    async def check_permissions(self) -> RedisCommandDeniedError | None:
        check_id = uuid4().hex
        load_key = f"{self.PERMISSION_CHECK_KEY_PREFIX}:{check_id}"
        queue_order_key = self._queue_order_key(f"permission-check:{check_id}")
        queue_expiry_key = self._queue_expiry_key(f"permission-check:{check_id}")
        request_id = "permission-check"
        try:
            await self.redis_client.script_load(TRY_RESERVE_SCRIPT)
            await self.redis_client.script_load(JOIN_QUEUE_SCRIPT)
            await self._join_queue_script(
                keys=[queue_order_key, queue_expiry_key], args=[request_id, self.QUEUE_PLACE_TTL_MILLISECONDS], client=self.redis_client
            )
            await self._try_reserve_script(
                keys=[load_key, queue_order_key, queue_expiry_key, load_key],
                args=[request_id, 1, self.RESERVATION_TTL_MILLISECONDS, 1],
                client=self.redis_client,
            )
            await self.redis_client.zcount(load_key, "-inf", "+inf")
            await self.redis_client.zrem(load_key, request_id)
        except RedisError as error:
            if self._is_refused_by_acl(error):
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
            self._record_redis_error(error)
            return ProviderLimitsCannotBeEnforced()

        self._record_redis_recovery()
        return ProviderLoads(load_by_provider_id={provider.id: int(load) for provider, load in zip(providers, loads)})

    async def reserve(
        self, request_id: str, provider: Provider, limit: QosLimit, router: Router
    ) -> ProviderReservation | ProviderReservationRefused | ProviderLimitsCannotBeEnforced:
        provider_load_key = self._load_key(provider.id)
        limited_providers = router.limited_open_providers
        try:
            reserved = await self._try_reserve_script(
                keys=[
                    provider_load_key,
                    self._queue_order_key(router.id),
                    self._queue_expiry_key(router.id),
                    *[self._load_key(router_provider.id) for router_provider in limited_providers],
                ],
                args=[
                    request_id,
                    self.NO_LIMIT if limit.is_unlimited else limit.max_concurrent_requests,
                    self.RESERVATION_TTL_MILLISECONDS,
                    *[router_provider.qos_limit.max_concurrent_requests for router_provider in limited_providers],
                ],
                client=self.redis_client,
            )
        except RedisError as error:
            self._record_redis_error(error)
            return ProviderLimitsCannotBeEnforced()

        self._record_redis_recovery()
        if not reserved:
            return ProviderReservationRefused()

        self._heartbeats[request_id] = asyncio.create_task(
            self._heartbeat(key=provider_load_key, request_id=request_id), name=f"reservation-heartbeat-{request_id}"
        )
        return ProviderReservation(provider=provider, request_id=request_id)

    async def _heartbeat(self, key: str, request_id: str) -> None:
        while True:
            await asyncio.sleep(self.HEARTBEAT_INTERVAL_SECONDS)
            try:
                now_ms = self._milliseconds(await self.redis_client.time())
                await self.redis_client.zadd(key, {request_id: now_ms + self.RESERVATION_TTL_MILLISECONDS}, xx=True)
            except RedisError:
                level = logging.DEBUG if self._redis_is_unreachable else logging.WARNING
                logger.log(level, "Failed to renew the provider reservation of request %s.", request_id)

    @classmethod
    def _record_redis_error(cls, error: RedisError) -> None:
        if cls._is_refused_by_acl(error):
            cls._record_acl_refusal(error)
            return
        cls._record_redis_outage()

    @staticmethod
    def _is_refused_by_acl(error: RedisError) -> bool:
        return isinstance(error, NoPermissionError) or str(error).startswith("ACL failure in script")

    @staticmethod
    def _record_acl_refusal(error: RedisError) -> None:
        logger.error("%s. They are not enforced.", RedisCommandDeniedError(reason=str(error)).message)

    @classmethod
    def _record_redis_outage(cls) -> None:
        if not cls._redis_is_unreachable:
            logger.exception("Redis is unreachable: provider limits are no longer enforced.")
            cls._redis_is_unreachable = True
        cls._requests_forwarded_without_applying_qos += 1

    @classmethod
    def _record_redis_recovery(cls) -> None:
        if cls._redis_is_unreachable:
            logger.info("Redis is reachable again: %s requests were forwarded without provider limits.", cls._requests_forwarded_without_applying_qos)
            cls._redis_is_unreachable = False
            cls._requests_forwarded_without_applying_qos = 0

    async def release(self, reservation: ProviderReservation) -> None:
        heartbeat = self._heartbeats.pop(reservation.request_id, None)
        if heartbeat is None:
            return

        heartbeat.cancel()

        try:
            # must stay the first await: on a client disconnect the request is cancelled at the first suspension,
            # and the ZREM is sent before the cancellation lands, so the place is freed at once
            await self.redis_client.zrem(self._load_key(reservation.provider.id), reservation.request_id)
        except RedisError:
            level = logging.DEBUG if self._redis_is_unreachable else logging.ERROR
            logger.log(level, "Failed to release the provider reservation of request %s.", reservation.request_id, exc_info=True)

        await asyncio.wait([heartbeat])

    async def join_queue(self, request_id: str, router: Router) -> None:
        try:
            await self._join_queue_script(
                keys=[self._queue_order_key(router.id), self._queue_expiry_key(router.id)],
                args=[request_id, self.QUEUE_PLACE_TTL_MILLISECONDS],
                client=self.redis_client,
            )
        except RedisError:
            level = logging.DEBUG if self._redis_is_unreachable else logging.WARNING
            logger.log(level, "Failed to queue request %s.", request_id, exc_info=True)

    async def leave_queue(self, request_id: str, router: Router) -> None:
        order_key, expiry_key = self._queue_order_key(router.id), self._queue_expiry_key(router.id)
        try:
            # must stay the first await, as in release(): a disconnected request still frees its place at once
            await self.redis_client.pipeline(transaction=False).zrem(order_key, request_id).zrem(expiry_key, request_id).execute()
        except RedisError:
            level = logging.DEBUG if self._redis_is_unreachable else logging.WARNING
            logger.log(level, "Failed to take request %s out of the queue: its place expires.", request_id, exc_info=True)

    async def wait_for_capacity(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    @classmethod
    def _load_key(cls, provider_id: int) -> str:
        return f"{cls.LOAD_KEY_PREFIX}:{provider_id}"

    @classmethod
    def _queue_order_key(cls, queue_id: int | str) -> str:
        return f"{cls.QUEUE_KEY_PREFIX}:{queue_id}"

    @classmethod
    def _queue_expiry_key(cls, queue_id: int | str) -> str:
        return f"{cls._queue_order_key(queue_id)}:expiry"

    @staticmethod
    def _milliseconds(redis_time: tuple[int, int]) -> int:
        seconds, microseconds = redis_time
        return seconds * 1000 + microseconds // 1000
