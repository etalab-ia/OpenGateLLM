from abc import ABC, abstractmethod


class BootstrapAuthorization(ABC):
    @abstractmethod
    async def get_platform_admin_ids(self) -> list[int]:
        pass

    @abstractmethod
    async def grant_platform_admin(self, user_id: int) -> None:
        pass
