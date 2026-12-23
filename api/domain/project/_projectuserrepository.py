from abc import ABC, abstractmethod

from api.domain.project.entities import ProjectUser, ProjectUserPage, ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError, ProjectUserNotFoundError
from api.domain.user.errors import UserNotFoundError


class ProjectUserRepository(ABC):
    @abstractmethod
    async def add_project_user(
        self, project_id: int, user_id: int, role: ProjectUserRole
    ) -> ProjectUser | ProjectNotFoundError | UserNotFoundError | ProjectUserAlreadyExistsError:
        pass

    @abstractmethod
    async def get_project_user(self, project_id: int, user_id: int) -> ProjectUser | ProjectUserNotFoundError:
        pass

    @abstractmethod
    async def update_project_user(self, project_user: ProjectUser) -> ProjectUser | ProjectUserNotFoundError:
        pass

    @abstractmethod
    async def delete_project_user(self, project_id: int, user_id: int) -> ProjectUser | ProjectUserNotFoundError:
        pass

    @abstractmethod
    async def delete_project_users(self, project_id: int) -> list[ProjectUser]:
        pass

    @abstractmethod
    async def get_project_users_page(self, project_id: int, limit: int, offset: int) -> ProjectUserPage:
        pass

    @abstractmethod
    async def remove_user_from_organization_projects(self, user_id: int, organization_id: int) -> list[ProjectUser]:
        pass
