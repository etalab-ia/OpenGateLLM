from abc import ABC, abstractmethod


class MonitoringAuthorization(ABC):
    @abstractmethod
    async def can_read_metrics(self, user_id: int) -> bool:
        pass
