from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectUserRepository
from api.domain.project.entities import ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError, UserCannotCreateProjectUserError
from api.domain.user.errors import UserNotFoundError


@dataclass
class CreateMyProjectUserCommand:
    authenticated_user_id: int
    project_id: int
    user_id: int
    role: ProjectUserRole


@dataclass
class CreateMyProjectUserUseCaseSuccess:
    project_user: ProjectUser


type CreateMyProjectUserUseCaseResult = (
    CreateMyProjectUserUseCaseSuccess | ProjectNotFoundError | UserNotFoundError | ProjectUserAlreadyExistsError | UserCannotCreateProjectUserError
)


class CreateMyProjectUserUseCase:
    def __init__(self, project_user_repository: ProjectUserRepository, project_authorization: ProjectAuthorization):
        self.project_user_repository = project_user_repository
        self.project_authorization = project_authorization

    async def execute(self, command: CreateMyProjectUserCommand) -> CreateMyProjectUserUseCaseResult:
        is_authorized = await self.project_authorization.can_create_my_project_user(
            user_id=command.authenticated_user_id, project_id=command.project_id
        )

        if not is_authorized:
            return UserCannotCreateProjectUserError(user_id=command.authenticated_user_id)

        result = await self.project_user_repository.add_project_user(project_id=command.project_id, user_id=command.user_id, role=command.role)

        match result:
            case ProjectUser() as project_user:
                pass
            case ProjectNotFoundError() | UserNotFoundError() | ProjectUserAlreadyExistsError() as error:
                return error

        match project_user.role:
            case ProjectUserRole.ADMIN:
                await self.project_authorization.add_project_admin(project_id=project_user.project_id, user_id=project_user.user_id)
            case ProjectUserRole.USER:
                await self.project_authorization.add_project_user(project_id=project_user.project_id, user_id=project_user.user_id)

        return CreateMyProjectUserUseCaseSuccess(project_user=project_user)
