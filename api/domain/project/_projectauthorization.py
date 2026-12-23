from abc import ABC, abstractmethod


class ProjectAuthorization(ABC):
    @abstractmethod
    async def can_read_project(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_read_my_project(self, user_id: int, project_id: int) -> bool:
        pass

    @abstractmethod
    async def can_read_my_projects(self, user_id: int, organization_id: int) -> bool:
        pass

    @abstractmethod
    async def can_update_project(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_update_my_project(self, user_id: int, project_id: int) -> bool:
        pass

    @abstractmethod
    async def can_create_project_user(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_create_my_project_user(self, user_id: int, project_id: int) -> bool:
        pass

    @abstractmethod
    async def can_update_project_user(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_update_my_project_user(self, user_id: int, project_id: int) -> bool:
        pass

    @abstractmethod
    async def can_delete_project_user(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_delete_my_project_user(self, user_id: int, project_id: int) -> bool:
        pass

    @abstractmethod
    async def can_delete_project(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_delete_my_project(self, user_id: int, project_id: int) -> bool:
        pass

    @abstractmethod
    async def register_project(self, project_id: int, organization_id: int) -> None:
        pass

    @abstractmethod
    async def unregister_project(self, project_id: int, organization_id: int) -> None:
        pass

    @abstractmethod
    async def add_project_admin(self, project_id: int, user_id: int) -> None:
        pass

    @abstractmethod
    async def add_project_user(self, project_id: int, user_id: int) -> None:
        pass

    @abstractmethod
    async def remove_project_admin(self, project_id: int, user_id: int) -> None:
        pass

    @abstractmethod
    async def remove_project_user(self, project_id: int, user_id: int) -> None:
        pass
