from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Literal

from api.domain.auth import AuthSsoSessionValidator
from api.domain.auth.errors import SSOAccessDeniedError, SsoInvalidSessionError, SsoProviderNotAvailableError
from api.domain.key import KeyRepository
from api.domain.key.entities import SYSTEM_PLAYGROUND_KEY_NAME, Key
from api.domain.organization import OrganizationAuthorization, OrganizationRepository
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.plan.errors import PlanNotFoundError
from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError
from api.domain.user import UserAuthorization, UserRepository
from api.domain.user.entities import PlatformAccess, PlatformPermission, User
from api.domain.user.errors import UserAlreadyExistsError, UserNotFoundError


@dataclass
class AuthSsoLoginCommand:
    session_cookie: str
    sub: str
    iss: str
    exp: int
    claims: dict[str, Any]


@dataclass
class AuthSsoLoginUseCaseSuccess:
    key: Key


type AuthSsoLoginUseCaseResult = (
    AuthSsoLoginUseCaseSuccess
    | SsoInvalidSessionError
    | SsoProviderNotAvailableError
    | PlanNotFoundError
    | OrganizationNotFoundError
    | UserAlreadyExistsError
    | UserNotFoundError
    | SSOAccessDeniedError
    | ProjectNotFoundError
    | ProjectUserAlreadyExistsError
)


class AuthSsoLoginUseCase:
    def __init__(
        self,
        key_repository: KeyRepository,
        organization_repository: OrganizationRepository,
        user_repository: UserRepository,
        auth_sso_session_validator: AuthSsoSessionValidator,
        user_authorization: UserAuthorization,
        organization_authorization: OrganizationAuthorization,
        project_repository: ProjectRepository,
        project_authorization: ProjectAuthorization,
        project_user_repository: ProjectUserRepository,
        auth_login_type: Literal["password", "oidc"],
        auth_sso_default_organization_id: int,
        auth_sso_default_plan_id: int,
    ):
        self.key_repository = key_repository
        self.organization_repository = organization_repository
        self.user_repository = user_repository
        self.auth_sso_session_validator = auth_sso_session_validator
        self.user_authorization = user_authorization
        self.organization_authorization = organization_authorization
        self.project_repository = project_repository
        self.project_authorization = project_authorization
        self.project_user_repository = project_user_repository

        self.auth_login_type = auth_login_type
        self.auth_sso_default_organization_id = auth_sso_default_organization_id
        self.auth_sso_default_plan_id = auth_sso_default_plan_id

    async def has_access(self, claims: dict[str, Any]) -> bool:
        """
        Dummy function, override is file to implement your own access policy.
        See https://docs.opengatellm.org/features/users_management/sso#custom-access-policy for more information.
        """
        return True

    async def get_user_name(self, claims: dict[str, Any]) -> str | None:
        """
        Dummy function, override is file to implement your own user name resolution logic.
        See https://docs.opengatellm.org/features/users_management/sso#custom-user-name-resolution for more information.
        """
        return None

    async def get_is_admin(self, claims: dict[str, Any]) -> bool:
        """
        Dummy function, override is file to choose which users are platform admins.
        See https://docs.opengatellm.org/features/users_management/sso#administration-rights for more information.
        """
        return False

    async def get_permissions(self, claims: dict[str, Any]) -> list[PlatformPermission]:
        """
        Dummy function, override is file to choose the platform permissions of the users.
        See https://docs.opengatellm.org/features/users_management/sso#administration-rights for more information.
        """
        return []

    async def get_organization_id(self, claims: dict[str, Any]) -> int:
        """
        Dummy function, override is file to implement your own organization resolution logic.
        See https://docs.opengatellm.org/features/users_management/sso#custom-organization-resolution for more information.
        """
        return self.auth_sso_default_organization_id

    async def get_plan_id(self, claims: dict[str, Any]) -> int:
        """
        Dummy function, override is file to implement your own plan resolution logic.
        See https://docs.opengatellm.org/features/users_management/sso#custom-access-policy for more information.
        """
        return self.auth_sso_default_plan_id

    async def execute(self, command: AuthSsoLoginCommand) -> AuthSsoLoginUseCaseResult:
        if self.auth_login_type != "oidc":
            return SsoInvalidSessionError()

        result = await self.auth_sso_session_validator.validate_session(session_cookie=command.session_cookie)
        match result:
            case str() as email:
                pass
            case error:
                return error

        try:
            if not await self.has_access(claims=command.claims):
                return SSOAccessDeniedError()

            user_name = await self.get_user_name(claims=command.claims)
            organization_id = await self.get_organization_id(claims=command.claims)
            is_admin = await self.get_is_admin(claims=command.claims)
            permissions = await self.get_permissions(claims=command.claims)
            plan_id = await self.get_plan_id(claims=command.claims)
        except Exception as e:
            return SsoProviderNotAvailableError()

        access = PlatformAccess(is_admin=is_admin, permissions=frozenset(permissions))

        result = await self.user_repository.get_user_by_iss_and_sub(iss=command.iss, sub=command.sub)
        match result:
            case User() as user:
                pass
            case UserNotFoundError():
                result = await self.user_repository.get_user_by_email(email=email)
                match result:
                    case User() as user:  # override sub/iss if the user previously logged in with another method (password or another SSO)
                        pass
                    case UserNotFoundError():
                        result = await self.user_repository.create_user(
                            plan_id=plan_id,
                            email=email,
                            name=user_name,
                            organization_id=organization_id,
                            sub=command.sub,
                            iss=command.iss,
                            claims=command.claims,
                        )
                        match result:
                            case User() as user:
                                pass
                            case error:
                                return error

                        default_project = await self.project_repository.get_default_project(organization_id=user.organization_id)
                        result = await self.project_user_repository.add_project_user(
                            project_id=default_project.id, user_id=user.id, role=ProjectUserRole.USER
                        )
                        match result:
                            case ProjectUser():
                                await self.organization_authorization.add_organization_user(organization_id=user.organization_id, user_id=user.id)
                                await self.project_authorization.add_project_user(project_id=default_project.id, user_id=user.id)
                            case error:
                                return error

        if user.need_to_update(
            email=email,
            name=user_name,
            organization_id=organization_id,
            plan_id=plan_id,
            iss=command.iss,
            sub=command.sub,
            claims=command.claims,
        ):
            previous_organization_id = user.organization_id
            user = user.model_copy(
                update={
                    "email": email,
                    "name": user_name,
                    "organization_id": organization_id,
                    "plan_id": plan_id,
                    "iss": command.iss,
                    "sub": command.sub,
                    "claims": command.claims,
                }
            )
            result = await self.user_repository.update_user(user=user)
            match result:
                case User() as user:
                    pass
                case error:
                    return error

            if previous_organization_id != user.organization_id:
                removed_project_users = await self.project_user_repository.remove_user_from_organization_projects(
                    user_id=user.id, organization_id=previous_organization_id
                )
                default_project = await self.project_repository.get_default_project(organization_id=user.organization_id)
                result = await self.project_user_repository.add_project_user(
                    project_id=default_project.id, user_id=user.id, role=ProjectUserRole.USER
                )
                match result:
                    case ProjectUser():
                        await self.organization_authorization.remove_organization_user(organization_id=previous_organization_id, user_id=user.id)
                        await self.organization_authorization.add_organization_user(organization_id=user.organization_id, user_id=user.id)
                        for removed_project_user in removed_project_users:
                            match removed_project_user.role:
                                case ProjectUserRole.ADMIN:
                                    await self.project_authorization.remove_project_admin(project_id=removed_project_user.project_id, user_id=user.id)
                                case ProjectUserRole.USER:
                                    await self.project_authorization.remove_project_user(project_id=removed_project_user.project_id, user_id=user.id)
                        await self.project_authorization.add_project_user(project_id=default_project.id, user_id=user.id)
                    case error:
                        return error

        current_access = await self.user_authorization.get_platform_access(user_id=user.id)
        if current_access != access:
            await self.user_authorization.change_platform_access(user_id=user.id, access=access)

        expires = datetime.fromtimestamp(timestamp=command.exp, tz=UTC)
        key = await self.key_repository.upsert_key(user_id=user.id, name=SYSTEM_PLAYGROUND_KEY_NAME, expire=expires)

        return AuthSsoLoginUseCaseSuccess(key=key)
