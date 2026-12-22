from dataclasses import dataclass

from api.domain import UtcDatetime
from api.domain.organization import OrganizationAuthorization
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.plan.errors import PlanNotFoundError
from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError
from api.domain.role import RoleRepository
from api.domain.role.entities import PermissionType
from api.domain.role.errors import RoleNotFoundError
from api.domain.user import UserAuthorization, UserPasswordEncoder, UserRepository
from api.domain.user.entities import User, UserPriority
from api.domain.user.errors import UserAlreadyExistsError, UserCannotCreateUserError, UserNotFoundError


@dataclass
class CreateUserCommand:
    authenticated_user_id: int
    email: str
    role_id: int
    plan_id: int
    organization_id: int
    password: str
    name: str | None = None
    expires: UtcDatetime | None = None
    priority: UserPriority = UserPriority()


@dataclass
class CreateUserUseCaseSuccess:
    user: User


type CreateUserUseCaseResult = (
    CreateUserUseCaseSuccess
    | UserAlreadyExistsError
    | RoleNotFoundError
    | PlanNotFoundError
    | OrganizationNotFoundError
    | UserCannotCreateUserError
    | ProjectNotFoundError
    | UserNotFoundError
    | ProjectUserAlreadyExistsError
)


class CreateUserUseCase:
    def __init__(
        self,
        user_repository: UserRepository,
        role_repository: RoleRepository,
        user_password_encoder: UserPasswordEncoder,
        user_authorization: UserAuthorization,
        organization_authorization: OrganizationAuthorization,
        project_repository: ProjectRepository,
        project_user_repository: ProjectUserRepository,
        project_authorization: ProjectAuthorization,
    ):
        self.user_repository = user_repository
        self.role_repository = role_repository
        self.user_password_encoder = user_password_encoder
        self.user_authorization = user_authorization
        self.organization_authorization = organization_authorization
        self.project_repository = project_repository
        self.project_user_repository = project_user_repository
        self.project_authorization = project_authorization

    async def execute(self, command: CreateUserCommand) -> CreateUserUseCaseResult:
        is_authorized = await self.user_authorization.can_create_user(user_id=command.authenticated_user_id, organization_id=command.organization_id)

        if not is_authorized:
            return UserCannotCreateUserError(user_id=command.authenticated_user_id)

        role = await self.role_repository.get_role_with_permissions_by_id(role_id=command.role_id)
        match role:
            case RoleNotFoundError() as error:
                return error

        password = self.user_password_encoder.encode_password(password=command.password)
        result = await self.user_repository.create_user(
            email=command.email,
            password=password,
            role_id=command.role_id,
            plan_id=command.plan_id,
            name=command.name,
            organization_id=command.organization_id,
            expires=command.expires,
            priority=command.priority,
        )

        match result:
            case User() as user:
                pass
            case error:
                return error

        default_project = await self.project_repository.get_default_project(organization_id=user.organization_id)
        result = await self.project_user_repository.add_project_user(project_id=default_project.id, user_id=user.id, role=ProjectUserRole.USER)

        match result:
            case ProjectUser() as project_user:
                await self.organization_authorization.add_organization_user(organization_id=user.organization_id, user_id=user.id)
                await self.project_authorization.add_project_user(project_id=project_user.project_id, user_id=user.id)
                if PermissionType.ADMIN in role.permissions:
                    await self.user_authorization.grant_platform_admin(user_id=user.id)
                return CreateUserUseCaseSuccess(user)
            case error:
                return error
