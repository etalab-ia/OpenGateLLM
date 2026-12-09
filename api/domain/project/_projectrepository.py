from abc import ABC, abstractmethod

from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.project.entities import Project


class ProjectRepository(ABC):
    @abstractmethod
    async def create_project(self, organization_id: int, name: str) -> Project | OrganizationNotFoundError:
        pass

    @abstractmethod
    async def get_projects(self, organization_id: int) -> list[Project]:
        pass
