from dataclasses import dataclass

from api.domain import SortOrder
from api.domain.project import ProjectAuthorization, ProjectRepository
from api.domain.project.entities import ProjectPage, ProjectSortField
from api.domain.project.errors import UserCannotReadProjectsError


@dataclass
class GetProjectsCommand:
    authenticated_user_id: int
    organization_id: int
    offset: int
    limit: int
    sort_by: ProjectSortField
    sort_order: SortOrder


@dataclass
class GetProjectsUseCaseSuccess:
    project_page: ProjectPage


type GetProjectsUseCaseResult = GetProjectsUseCaseSuccess | UserCannotReadProjectsError


class GetProjectsUseCase:
    def __init__(self, project_repository: ProjectRepository, project_authorization: ProjectAuthorization):
        self.project_repository = project_repository
        self.project_authorization = project_authorization

    async def execute(self, command: GetProjectsCommand) -> GetProjectsUseCaseResult:
        is_authorized = await self.project_authorization.can_read_project(user_id=command.authenticated_user_id)

        if not is_authorized:
            return UserCannotReadProjectsError(user_id=command.authenticated_user_id)

        project_page = await self.project_repository.get_projects_page(
            organization_id=command.organization_id,
            limit=command.limit,
            offset=command.offset,
            sort_by=command.sort_by,
            sort_order=command.sort_order,
        )

        return GetProjectsUseCaseSuccess(project_page=project_page)
