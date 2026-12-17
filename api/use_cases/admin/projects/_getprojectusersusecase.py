from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUserPage
from api.domain.project.errors import ProjectNotFoundError, UserCannotReadProjectUsersError


@dataclass
class GetProjectUsersCommand:
    authenticated_user_id: int
    organization_id: int
    project_id: int
    offset: int
    limit: int


@dataclass
class GetProjectUsersUseCaseSuccess:
    project_user_page: ProjectUserPage


type GetProjectUsersUseCaseResult = GetProjectUsersUseCaseSuccess | ProjectNotFoundError | UserCannotReadProjectUsersError


class GetProjectUsersUseCase:
    def __init__(
        self, project_repository: ProjectRepository, project_user_repository: ProjectUserRepository, project_authorization: ProjectAuthorization
    ):
        self.project_repository = project_repository
        self.project_user_repository = project_user_repository
        self.project_authorization = project_authorization

    async def execute(self, command: GetProjectUsersCommand) -> GetProjectUsersUseCaseResult:
        is_authorized = await self.project_authorization.can_read_project(user_id=command.authenticated_user_id)

        if not is_authorized:
            return UserCannotReadProjectUsersError(user_id=command.authenticated_user_id)

        match await self.project_repository.get_project_by_id(project_id=command.project_id):
            case Project() as project:
                pass
            case ProjectNotFoundError() as error:
                return error

        if project.organization_id != command.organization_id:
            return ProjectNotFoundError(id=command.project_id)

        project_user_page = await self.project_user_repository.get_project_users_page(
            project_id=command.project_id, limit=command.limit, offset=command.offset
        )

        return GetProjectUsersUseCaseSuccess(project_user_page=project_user_page)
