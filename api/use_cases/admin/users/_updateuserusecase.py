from dataclasses import dataclass

from pydantic import SecretStr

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
from api.domain.user.errors import IncorrectCurrentPasswordError, UserAlreadyExistsError, UserCannotUpdateUserError, UserNotFoundError


@dataclass
class UpdateUserCommand:
    authenticated_user_id: int
    user_id: int
    email: str
    name: str | None
    role_id: int
    plan_id: int
    organization_id: int
    expires: UtcDatetime | None
    priority: UserPriority
    current_password: str | None = None
    new_password: str | None = None


@dataclass
class UpdateUserUseCaseSuccess:
    user: User


type UpdateUserUseCaseResult = (
    UpdateUserUseCaseSuccess
    | UserNotFoundError
    | UserAlreadyExistsError
    | RoleNotFoundError
    | PlanNotFoundError
    | OrganizationNotFoundError
    | IncorrectCurrentPasswordError
    | UserCannotUpdateUserError
    | ProjectNotFoundError
    | ProjectUserAlreadyExistsError
)


class UpdateUserUseCase:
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

    async def execute(self, command: UpdateUserCommand) -> UpdateUserUseCaseResult:
        is_authorized = await self.user_authorization.can_update_user(user_id=command.authenticated_user_id, target_user_id=command.user_id)

        if not is_authorized:
            return UserCannotUpdateUserError(user_id=command.authenticated_user_id)

        result = await self.user_repository.get_user_by_id(user_id=command.user_id)
        match result:
            case UserNotFoundError() as error:
                return error
            case User() as existing_user:
                pass

        if command.new_password is None:
            password = existing_user.password
        elif command.current_password is None:
            password = SecretStr(self.user_password_encoder.encode_password(password=command.new_password))
        elif existing_user.password is not None and self.user_password_encoder.validate_password(
            password=command.current_password, encoded_password=existing_user.password.get_secret_value()
        ):
            password = SecretStr(self.user_password_encoder.encode_password(password=command.new_password))
        else:
            return IncorrectCurrentPasswordError(user_id=existing_user.id)

        admin_status = await self._get_admin_status(previous_role_id=existing_user.role_id, new_role_id=command.role_id)
        match admin_status:
            case RoleNotFoundError() as error:
                return error
            case (was_admin, is_admin):
                pass

        updated_user = existing_user.model_copy(
            update={
                "email": command.email,
                "role_id": command.role_id,
                "plan_id": command.plan_id,
                "priority": command.priority,
                "name": command.name,
                "organization_id": command.organization_id,
                "expires": command.expires,
                "password": password,
            }
        )

        result = await self.user_repository.update_user(user=updated_user)

        match result:
            case User() as user:
                pass
            case error:
                return error

        is_moved = existing_user.organization_id != user.organization_id
        if is_moved:
            removed_project_users = await self.project_user_repository.remove_user_from_organization_projects(
                user_id=user.id, organization_id=existing_user.organization_id
            )
            default_project = await self.project_repository.get_default_project(organization_id=user.organization_id)
            result = await self.project_user_repository.add_project_user(project_id=default_project.id, user_id=user.id, role=ProjectUserRole.USER)
            match result:
                case ProjectUser():
                    pass
                case error:
                    return error

        if is_admin and not was_admin:
            await self.user_authorization.grant_platform_admin(user_id=user.id)
        if was_admin and not is_admin:
            await self.user_authorization.revoke_platform_admin(user_id=user.id)
        if is_moved:
            await self.organization_authorization.remove_organization_user(organization_id=existing_user.organization_id, user_id=user.id)
            await self.organization_authorization.add_organization_user(organization_id=user.organization_id, user_id=user.id)
            for removed_project_user in removed_project_users:
                match removed_project_user.role:
                    case ProjectUserRole.ADMIN:
                        await self.project_authorization.remove_project_admin(project_id=removed_project_user.project_id, user_id=user.id)
                    case ProjectUserRole.USER:
                        await self.project_authorization.remove_project_user(project_id=removed_project_user.project_id, user_id=user.id)
            await self.project_authorization.add_project_user(project_id=default_project.id, user_id=user.id)
        return UpdateUserUseCaseSuccess(user)

    async def _get_admin_status(self, previous_role_id: int, new_role_id: int) -> tuple[bool, bool] | RoleNotFoundError:
        if previous_role_id == new_role_id:
            return False, False

        previous_role = await self.role_repository.get_role_with_permissions_by_id(role_id=previous_role_id)
        match previous_role:
            case RoleNotFoundError() as error:
                return error

        new_role = await self.role_repository.get_role_with_permissions_by_id(role_id=new_role_id)
        match new_role:
            case RoleNotFoundError() as error:
                return error

        return PermissionType.ADMIN in previous_role.permissions, PermissionType.ADMIN in new_role.permissions
