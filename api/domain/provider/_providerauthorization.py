from abc import ABC, abstractmethod


class ProviderAuthorization(ABC):
    @abstractmethod
    async def can_read_provider(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_update_provider(self, user_id: int, router_id: int) -> bool:
        pass
