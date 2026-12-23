from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserNotFoundError, UserCannotUpdateProjectUserError


@dataclass
class UpdateProjectUserCommand:
    """Full replacement of the project user persisted fields."""

    authenticated_user_id: int
    organization_id: int
    project_id: int
    user_id: int
    role: ProjectUserRole


@dataclass
class UpdateProjectUserUseCaseSuccess:
    project_user: ProjectUser


type UpdateProjectUserUseCaseResult = (
    UpdateProjectUserUseCaseSuccess | ProjectNotFoundError | ProjectUserNotFoundError | UserCannotUpdateProjectUserError
)


class UpdateProjectUserUseCase:
    def __init__(
        self, project_repository: ProjectRepository, project_user_repository: ProjectUserRepository, project_authorization: ProjectAuthorization
    ):
        self.project_repository = project_repository
        self.project_user_repository = project_user_repository
        self.project_authorization = project_authorization

    async def execute(self, command: UpdateProjectUserCommand) -> UpdateProjectUserUseCaseResult:
        is_authorized = await self.project_authorization.can_update_project_user(user_id=command.authenticated_user_id)

        if not is_authorized:
            return UserCannotUpdateProjectUserError(user_id=command.authenticated_user_id)

        match await self.project_repository.get_project_by_id(project_id=command.project_id):
            case Project() as project:
                pass
            case ProjectNotFoundError() as error:
                return error

        if project.organization_id != command.organization_id:
            return ProjectNotFoundError(id=command.project_id)

        match await self.project_user_repository.get_project_user(project_id=project.id, user_id=command.user_id):
            case ProjectUser() as project_user:
                pass
            case ProjectUserNotFoundError() as error:
                return error

        # Writing a tuple OpenFGA already holds fails: an unchanged role writes nothing.
        if project_user.role == command.role:
            return UpdateProjectUserUseCaseSuccess(project_user=project_user)

        match await self.project_user_repository.update_project_user(project_user=project_user.with_role(command.role)):
            case ProjectUser() as updated_project_user:
                pass
            case ProjectUserNotFoundError() as error:
                return error

        match updated_project_user.role:
            case ProjectUserRole.ADMIN:
                await self.project_authorization.remove_project_user(project_id=project.id, user_id=command.user_id)
                await self.project_authorization.add_project_admin(project_id=project.id, user_id=command.user_id)
            case ProjectUserRole.USER:
                await self.project_authorization.remove_project_admin(project_id=project.id, user_id=command.user_id)
                await self.project_authorization.add_project_user(project_id=project.id, user_id=command.user_id)

        return UpdateProjectUserUseCaseSuccess(project_user=updated_project_user)
