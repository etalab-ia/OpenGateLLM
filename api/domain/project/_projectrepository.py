from abc import ABC, abstractmethod

from api.domain import SortOrder
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.project.entities import Project, ProjectPage, ProjectSortField
from api.domain.project.errors import ProjectNotFoundError


class ProjectRepository(ABC):
    @abstractmethod
    async def create_project(self, organization_id: int, name: str, default: bool) -> Project | OrganizationNotFoundError:
        pass

    @abstractmethod
    async def get_project_by_id(self, project_id: int) -> Project | ProjectNotFoundError:
        pass

    @abstractmethod
    async def get_default_project(self, organization_id: int) -> Project:
        pass

    @abstractmethod
    async def get_projects(self, organization_id: int) -> list[Project]:
        pass

    @abstractmethod
    async def get_projects_page(self, organization_id: int, limit: int, offset: int, sort_by: ProjectSortField, sort_order: SortOrder) -> ProjectPage:
        pass

    @abstractmethod
    async def update_project(self, project: Project) -> Project | ProjectNotFoundError:
        pass

    @abstractmethod
    async def delete_project(self, project_id: int) -> Project | ProjectNotFoundError:
        pass
