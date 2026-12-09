from abc import ABC, abstractmethod


class ProjectAuthorization(ABC):
    @abstractmethod
    async def register_project(self, project_id: int, organization_id: int) -> None:
        pass
