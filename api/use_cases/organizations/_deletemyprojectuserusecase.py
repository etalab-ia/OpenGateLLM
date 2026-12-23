from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectUserRepository
from api.domain.project.entities import ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectUserNotFoundError, UserCannotDeleteProjectUserError


@dataclass
class DeleteMyProjectUserCommand:
    authenticated_user_id: int
    project_id: int
    user_id: int


@dataclass
class DeleteMyProjectUserUseCaseSuccess:
    project_user: ProjectUser


type DeleteMyProjectUserUseCaseResult = DeleteMyProjectUserUseCaseSuccess | ProjectUserNotFoundError | UserCannotDeleteProjectUserError


class DeleteMyProjectUserUseCase:
    def __init__(self, project_user_repository: ProjectUserRepository, project_authorization: ProjectAuthorization):
        self.project_user_repository = project_user_repository
        self.project_authorization = project_authorization

    async def execute(self, command: DeleteMyProjectUserCommand) -> DeleteMyProjectUserUseCaseResult:
        is_authorized = await self.project_authorization.can_delete_my_project_user(
            user_id=command.authenticated_user_id, project_id=command.project_id
        )

        if not is_authorized:
            return UserCannotDeleteProjectUserError(user_id=command.authenticated_user_id)

        match await self.project_user_repository.delete_project_user(project_id=command.project_id, user_id=command.user_id):
            case ProjectUser() as deleted_project_user:
                pass
            case ProjectUserNotFoundError() as error:
                return error

        match deleted_project_user.role:
            case ProjectUserRole.ADMIN:
                await self.project_authorization.remove_project_admin(project_id=command.project_id, user_id=command.user_id)
            case ProjectUserRole.USER:
                await self.project_authorization.remove_project_user(project_id=command.project_id, user_id=command.user_id)

        return DeleteMyProjectUserUseCaseSuccess(project_user=deleted_project_user)
