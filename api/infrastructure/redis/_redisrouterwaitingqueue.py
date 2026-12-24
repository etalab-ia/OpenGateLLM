import asyncio
import logging
from pathlib import Path
from uuid import uuid4

import anyio
from redis.asyncio import Redis as AsyncRedis
from redis.exceptions import RedisError

from api.domain.router._routerwaitingqueue import RouterWaitingQueue
from api.domain.router.entities import Router
from api.domain.user.entities import UserPriority

from ._redisoutagerecorder import RedisCommandDeniedError, RedisOutageRecorder

logger = logging.getLogger(__name__)

JOIN_QUEUE_SCRIPT = (Path(__file__).parent / "scripts" / "join_queue.lua").read_text()


class RedisRouterWaitingQueue(RouterWaitingQueue):
    QUEUE_KEY_PREFIX = "ogl_qos:queue"
    QUEUE_PLACE_TTL_MILLISECONDS = 5_000
    ARRIVAL_TIME_DIGITS = 13  # an arrival time in ms has 13 digits until 2286
    PRIORITY_SCORE_GAP = 10**ARRIVAL_TIME_DIGITS

    def __init__(self, redis_client: AsyncRedis):
        self.redis_client = redis_client
        self._join_queue_script = redis_client.register_script(JOIN_QUEUE_SCRIPT)

    async def check_permissions(self) -> RedisCommandDeniedError | None:
        queue_id = f"permission-check:{uuid4().hex}"
        request_id = "permission-check"
        try:
            await self.redis_client.script_load(JOIN_QUEUE_SCRIPT)
            await self._add_place(queue_id, request_id, UserPriority())
            await self._remove_place(queue_id, request_id)
        except RedisError as error:
            if RedisOutageRecorder.is_refused_by_acl(error):
                return RedisCommandDeniedError(reason=str(error))
            raise

        return None

    async def join_queue(self, request_id: str, priority: UserPriority, router: Router) -> None:
        try:
            await self._add_place(router.id, request_id, priority)
        except RedisError:
            level = RedisOutageRecorder.level_unless_unreachable(logging.WARNING)
            logger.log(level, "Failed to queue request %s.", request_id, exc_info=True)

    async def _add_place(self, queue_id: int | str, request_id: str, priority: UserPriority) -> None:
        await self._join_queue_script(
            keys=[self.queue_key(queue_id), self.expiry_key(queue_id)],
            args=[request_id, self.priority_score(priority), self.QUEUE_PLACE_TTL_MILLISECONDS],
            client=self.redis_client,
        )

    async def leave_queue(self, request_id: str, router: Router) -> None:
        try:
            # shielded: cancelling join_queue closes its Redis connection, and this command would then be cancelled too,
            # while it opens another one
            with anyio.CancelScope(shield=True):
                await self._remove_place(router.id, request_id)
        except RedisError:
            level = RedisOutageRecorder.level_unless_unreachable(logging.WARNING)
            logger.log(level, "Failed to take request %s out of the queue: its place expires.", request_id, exc_info=True)

    async def _remove_place(self, queue_id: int | str, request_id: str) -> None:
        pipeline = self.redis_client.pipeline(transaction=False)
        await pipeline.zrem(self.queue_key(queue_id), request_id).zrem(self.expiry_key(queue_id), request_id).execute()

    async def wait_before_retrying(self, seconds: float) -> None:
        await asyncio.sleep(seconds)

    @classmethod
    def priority_score(cls, priority: UserPriority) -> int:
        return priority.value * cls.PRIORITY_SCORE_GAP

    @classmethod
    def queue_key(cls, queue_id: int | str) -> str:
        return f"{cls.QUEUE_KEY_PREFIX}:{queue_id}"

    @classmethod
    def expiry_key(cls, queue_id: int | str) -> str:
        return f"{cls.queue_key(queue_id)}:expiry"
