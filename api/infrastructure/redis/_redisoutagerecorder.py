from dataclasses import dataclass
import logging
from typing import ClassVar

from redis.exceptions import NoPermissionError, RedisError

logger = logging.getLogger(__name__)


@dataclass
class RedisCommandDeniedError:
    reason: str

    @property
    def message(self) -> str:
        return f"The Redis user is not allowed to run a command the provider limits need: {self.reason}"


class RedisOutageRecorder:
    _redis_is_unreachable: ClassVar[bool] = False
    _requests_forwarded_without_applying_qos: ClassVar[int] = 0

    @classmethod
    def record_error(cls, error: RedisError) -> None:
        if cls.is_refused_by_acl(error):
            cls._record_acl_refusal(error)
            return
        cls._record_outage()

    @staticmethod
    def is_refused_by_acl(error: RedisError) -> bool:
        return isinstance(error, NoPermissionError) or str(error).startswith("ACL failure in script")

    @staticmethod
    def _record_acl_refusal(error: RedisError) -> None:
        logger.error("%s. They are not enforced.", RedisCommandDeniedError(reason=str(error)).message)

    @classmethod
    def _record_outage(cls) -> None:
        if not cls._redis_is_unreachable:
            logger.exception("Redis is unreachable: provider limits are no longer enforced.")
            cls._redis_is_unreachable = True
        cls._requests_forwarded_without_applying_qos += 1

    @classmethod
    def record_recovery(cls) -> None:
        if cls._redis_is_unreachable:
            logger.info("Redis is reachable again: %s requests were forwarded without provider limits.", cls._requests_forwarded_without_applying_qos)
            cls._redis_is_unreachable = False
            cls._requests_forwarded_without_applying_qos = 0

    @classmethod
    def level_unless_unreachable(cls, level: int) -> int:
        return logging.DEBUG if cls._redis_is_unreachable else level
