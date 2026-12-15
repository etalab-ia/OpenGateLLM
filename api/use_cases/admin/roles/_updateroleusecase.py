from dataclasses import dataclass

from api.domain.role import PermissionRepository, RoleAuthorization, RoleRepository
from api.domain.role.entities import PermissionType, Role
from api.domain.role.errors import RoleAdminPermissionChangeError, RoleAlreadyExistsError, RoleNotFoundError, UserCannotUpdateRoleError


@dataclass
class UpdateRoleCommand:
    """Full replacement of the role persisted fields: empty lists clear permissions."""

    authenticated_user_id: int
    role_id: int
    name: str
    permissions: list[PermissionType]


@dataclass
class UpdateRoleUseCaseSuccess:
    role: Role


type UpdateRoleUseCaseResult = (
    UpdateRoleUseCaseSuccess | RoleNotFoundError | RoleAlreadyExistsError | RoleAdminPermissionChangeError | UserCannotUpdateRoleError
)


class UpdateRoleUseCase:
    def __init__(
        self,
        role_repository: RoleRepository,
        permission_repository: PermissionRepository,
        role_authorization: RoleAuthorization,
    ):
        self.role_repository = role_repository
        self.permission_repository = permission_repository
        self.role_authorization = role_authorization

    async def execute(self, command: UpdateRoleCommand) -> UpdateRoleUseCaseResult:
        is_authorized = await self.role_authorization.can_update_role(user_id=command.authenticated_user_id, role_id=command.role_id)
        if not is_authorized:
            return UserCannotUpdateRoleError(user_id=command.authenticated_user_id)

        role = await self.role_repository.get_role_with_permissions_and_limits_by_id(role_id=command.role_id)
        if isinstance(role, RoleNotFoundError):
            return role

        if (PermissionType.ADMIN in role.permissions) != (PermissionType.ADMIN in command.permissions):
            return RoleAdminPermissionChangeError(id=role.id)

        role_to_persist = role.with_name(command.name).with_permissions(command.permissions)

        await self.permission_repository.delete_permissions_by_role_id(command.role_id)
        await self.permission_repository.create_permissions(role_id=role.id, permissions=command.permissions)

        if role_to_persist == role:
            return UpdateRoleUseCaseSuccess(role=role)

        update_result = await self.role_repository.update_role(role=role_to_persist)

        match update_result:
            case Role() as updated_role:
                return UpdateRoleUseCaseSuccess(role=updated_role)
            case error:
                return error
