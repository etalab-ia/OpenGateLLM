from abc import ABC, abstractmethod

from api.domain.user.entities import PlatformAccess


class UserAuthorization(ABC):
    @abstractmethod
    async def can_create_user(self, user_id: int, organization_id: int) -> bool:
        pass

    @abstractmethod
    async def can_delete_user(self, user_id: int, target_user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_read_users(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_read_user(self, user_id: int, target_user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_update_user(self, user_id: int, target_user_id: int) -> bool:
        pass

    @abstractmethod
    async def grant_platform_admin(self, user_id: int) -> None:
        pass

    @abstractmethod
    async def revoke_platform_admin(self, user_id: int) -> None:
        pass

    @abstractmethod
    async def is_platform_admin(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def get_platform_access(self, user_id: int) -> PlatformAccess:
        pass

    @abstractmethod
    async def get_platform_accesses(self) -> dict[int, PlatformAccess]:
        pass

    @abstractmethod
    async def change_platform_access(self, user_id: int, access: PlatformAccess) -> None:
        pass
