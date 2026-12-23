from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectUserRepository
from api.domain.project.entities import ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectUserNotFoundError, UserCannotUpdateProjectUserError


@dataclass
class UpdateMyProjectUserCommand:
    """Full replacement of the project user persisted fields."""

    authenticated_user_id: int
    project_id: int
    user_id: int
    role: ProjectUserRole


@dataclass
class UpdateMyProjectUserUseCaseSuccess:
    project_user: ProjectUser


type UpdateMyProjectUserUseCaseResult = UpdateMyProjectUserUseCaseSuccess | ProjectUserNotFoundError | UserCannotUpdateProjectUserError


class UpdateMyProjectUserUseCase:
    def __init__(self, project_user_repository: ProjectUserRepository, project_authorization: ProjectAuthorization):
        self.project_user_repository = project_user_repository
        self.project_authorization = project_authorization

    async def execute(self, command: UpdateMyProjectUserCommand) -> UpdateMyProjectUserUseCaseResult:
        is_authorized = await self.project_authorization.can_update_my_project_user(
            user_id=command.authenticated_user_id, project_id=command.project_id
        )

        if not is_authorized:
            return UserCannotUpdateProjectUserError(user_id=command.authenticated_user_id)

        match await self.project_user_repository.get_project_user(project_id=command.project_id, user_id=command.user_id):
            case ProjectUser() as project_user:
                pass
            case ProjectUserNotFoundError() as error:
                return error

        # Writing a tuple OpenFGA already holds fails: an unchanged role writes nothing.
        if project_user.role == command.role:
            return UpdateMyProjectUserUseCaseSuccess(project_user=project_user)

        match await self.project_user_repository.update_project_user(project_user=project_user.with_role(command.role)):
            case ProjectUser() as updated_project_user:
                pass
            case ProjectUserNotFoundError() as error:
                return error

        match updated_project_user.role:
            case ProjectUserRole.ADMIN:
                await self.project_authorization.remove_project_user(project_id=command.project_id, user_id=command.user_id)
                await self.project_authorization.add_project_admin(project_id=command.project_id, user_id=command.user_id)
            case ProjectUserRole.USER:
                await self.project_authorization.remove_project_admin(project_id=command.project_id, user_id=command.user_id)
                await self.project_authorization.add_project_user(project_id=command.project_id, user_id=command.user_id)

        return UpdateMyProjectUserUseCaseSuccess(project_user=updated_project_user)
