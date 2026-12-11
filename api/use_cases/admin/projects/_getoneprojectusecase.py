from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectRepository
from api.domain.project.entities import Project
from api.domain.project.errors import ProjectNotFoundError, UserCannotReadProjectError


@dataclass
class GetOneProjectCommand:
    authenticated_user_id: int
    organization_id: int
    project_id: int


@dataclass
class GetOneProjectUseCaseSuccess:
    project: Project


type GetOneProjectUseCaseResult = GetOneProjectUseCaseSuccess | ProjectNotFoundError | UserCannotReadProjectError


class GetOneProjectUseCase:
    def __init__(self, project_repository: ProjectRepository, project_authorization: ProjectAuthorization):
        self.project_repository = project_repository
        self.project_authorization = project_authorization

    async def execute(self, command: GetOneProjectCommand) -> GetOneProjectUseCaseResult:
        if not await self.project_authorization.can_read_project(user_id=command.authenticated_user_id):
            return UserCannotReadProjectError(user_id=command.authenticated_user_id)

        match await self.project_repository.get_project_by_id(project_id=command.project_id):
            case ProjectNotFoundError() as error:
                return error
            case Project() as project:
                pass

        if project.organization_id != command.organization_id:
            return ProjectNotFoundError(id=command.project_id)

        return GetOneProjectUseCaseSuccess(project=project)
