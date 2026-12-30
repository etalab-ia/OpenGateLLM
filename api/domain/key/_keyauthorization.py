from abc import ABC, abstractmethod


class KeyAuthorization(ABC):
    @abstractmethod
    async def can_create_key(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_read_keys(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_read_key(self, user_id: int, key_id: int) -> bool:
        pass

    @abstractmethod
    async def can_delete_key(self, user_id: int, key_id: int) -> bool:
        pass
