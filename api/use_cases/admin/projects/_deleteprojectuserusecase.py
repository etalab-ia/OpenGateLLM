from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUser, ProjectUserRole
from api.domain.project.errors import (
    ProjectNotFoundError,
    ProjectUserNotFoundError,
    UserCannotDeleteProjectUserError,
    UserNotRemovableFromDefaultProjectError,
)


@dataclass
class DeleteProjectUserCommand:
    authenticated_user_id: int
    organization_id: int
    project_id: int
    user_id: int


@dataclass
class DeleteProjectUserUseCaseSuccess:
    project_user: ProjectUser


type DeleteProjectUserUseCaseResult = (
    DeleteProjectUserUseCaseSuccess
    | ProjectNotFoundError
    | ProjectUserNotFoundError
    | UserCannotDeleteProjectUserError
    | UserNotRemovableFromDefaultProjectError
)


class DeleteProjectUserUseCase:
    def __init__(
        self, project_repository: ProjectRepository, project_user_repository: ProjectUserRepository, project_authorization: ProjectAuthorization
    ):
        self.project_repository = project_repository
        self.project_user_repository = project_user_repository
        self.project_authorization = project_authorization

    async def execute(self, command: DeleteProjectUserCommand) -> DeleteProjectUserUseCaseResult:
        is_authorized = await self.project_authorization.can_delete_project_user(user_id=command.authenticated_user_id)

        if not is_authorized:
            return UserCannotDeleteProjectUserError(user_id=command.authenticated_user_id)

        match await self.project_repository.get_project_by_id(project_id=command.project_id):
            case Project() as project:
                pass
            case ProjectNotFoundError() as error:
                return error

        if project.organization_id != command.organization_id:
            return ProjectNotFoundError(id=command.project_id)

        if project.default:
            return UserNotRemovableFromDefaultProjectError(user_id=command.user_id, project_id=project.id)

        match await self.project_user_repository.delete_project_user(project_id=project.id, user_id=command.user_id):
            case ProjectUser() as deleted_project_user:
                pass
            case ProjectUserNotFoundError() as error:
                return error

        match deleted_project_user.role:
            case ProjectUserRole.ADMIN:
                await self.project_authorization.remove_project_admin(project_id=project.id, user_id=command.user_id)
            case ProjectUserRole.USER:
                await self.project_authorization.remove_project_user(project_id=project.id, user_id=command.user_id)

        return DeleteProjectUserUseCaseSuccess(project_user=deleted_project_user)
