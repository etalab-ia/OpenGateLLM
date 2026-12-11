from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectRepository
from api.domain.project.entities import Project
from api.domain.project.errors import ProjectNotFoundError, UserCannotReadProjectError


@dataclass
class GetMyProjectCommand:
    authenticated_user_id: int
    project_id: int


@dataclass
class GetMyProjectUseCaseSuccess:
    project: Project


type GetMyProjectUseCaseResult = GetMyProjectUseCaseSuccess | ProjectNotFoundError | UserCannotReadProjectError


class GetMyProjectUseCase:
    def __init__(self, project_repository: ProjectRepository, project_authorization: ProjectAuthorization):
        self.project_repository = project_repository
        self.project_authorization = project_authorization

    async def execute(self, command: GetMyProjectCommand) -> GetMyProjectUseCaseResult:
        # Read before checking: an unknown project has no relation in OpenFGA, so the check would answer 403 instead of 404.
        result = await self.project_repository.get_project_by_id(project_id=command.project_id)
        match result:
            case Project() as project:
                pass
            case ProjectNotFoundError() as error:
                return error

        is_authorized = await self.project_authorization.can_read_my_project(user_id=command.authenticated_user_id, project_id=project.id)
        if not is_authorized:
            return UserCannotReadProjectError(user_id=command.authenticated_user_id)

        return GetMyProjectUseCaseSuccess(project=project)
