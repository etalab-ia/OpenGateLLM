from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUser, ProjectUserRole
from api.domain.project.errors import (
    ProjectNotFoundError,
    ProjectUserAlreadyExistsError,
    UserCannotCreateProjectUserError,
    UserNotInProjectOrganizationError,
)
from api.domain.user import UserRepository
from api.domain.user.entities import User
from api.domain.user.errors import UserNotFoundError


@dataclass
class CreateProjectUserCommand:
    authenticated_user_id: int
    organization_id: int
    project_id: int
    user_id: int
    role: ProjectUserRole


@dataclass
class CreateProjectUserUseCaseSuccess:
    project_user: ProjectUser


type CreateProjectUserUseCaseResult = (
    CreateProjectUserUseCaseSuccess
    | ProjectNotFoundError
    | UserNotFoundError
    | UserNotInProjectOrganizationError
    | ProjectUserAlreadyExistsError
    | UserCannotCreateProjectUserError
)


class CreateProjectUserUseCase:
    def __init__(
        self,
        project_repository: ProjectRepository,
        project_user_repository: ProjectUserRepository,
        user_repository: UserRepository,
        project_authorization: ProjectAuthorization,
    ):
        self.project_repository = project_repository
        self.project_user_repository = project_user_repository
        self.user_repository = user_repository
        self.project_authorization = project_authorization

    async def execute(self, command: CreateProjectUserCommand) -> CreateProjectUserUseCaseResult:
        is_authorized = await self.project_authorization.can_create_project_user(user_id=command.authenticated_user_id)

        if not is_authorized:
            return UserCannotCreateProjectUserError(user_id=command.authenticated_user_id)

        match await self.project_repository.get_project_by_id(project_id=command.project_id):
            case Project() as project:
                pass
            case ProjectNotFoundError() as error:
                return error

        if project.organization_id != command.organization_id:
            return ProjectNotFoundError(id=command.project_id)

        match await self.user_repository.get_user_by_id(user_id=command.user_id):
            case User() as user:
                pass
            case UserNotFoundError() as error:
                return error

        if user.organization_id != project.organization_id:
            return UserNotInProjectOrganizationError(user_id=user.id, project_id=project.id)

        result = await self.project_user_repository.add_project_user(project_id=project.id, user_id=command.user_id, role=command.role)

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

        return CreateProjectUserUseCaseSuccess(project_user=project_user)
