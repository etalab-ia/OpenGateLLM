from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectRepository
from api.domain.project.entities import Project
from api.domain.project.errors import ProjectNotFoundError, UserCannotUpdateProjectError


@dataclass
class UpdateProjectCommand:
    """Full replacement of the project persisted fields."""

    authenticated_user_id: int
    organization_id: int
    project_id: int
    name: str


@dataclass
class UpdateProjectUseCaseSuccess:
    project: Project


type UpdateProjectUseCaseResult = UpdateProjectUseCaseSuccess | ProjectNotFoundError | UserCannotUpdateProjectError


class UpdateProjectUseCase:
    def __init__(self, project_repository: ProjectRepository, project_authorization: ProjectAuthorization):
        self.project_repository = project_repository
        self.project_authorization = project_authorization

    async def execute(self, command: UpdateProjectCommand) -> UpdateProjectUseCaseResult:
        is_authorized = await self.project_authorization.can_update_project(user_id=command.authenticated_user_id)

        if not is_authorized:
            return UserCannotUpdateProjectError(user_id=command.authenticated_user_id)

        result = await self.project_repository.get_project_by_id(project_id=command.project_id)

        match result:
            case Project() as project:
                pass
            case ProjectNotFoundError() as error:
                return error

        if project.organization_id != command.organization_id:
            return ProjectNotFoundError(id=command.project_id)

        result = await self.project_repository.update_project(project=project.with_name(command.name))

        match result:
            case Project() as updated_project:
                return UpdateProjectUseCaseSuccess(project=updated_project)
            case ProjectNotFoundError() as error:
                return error
