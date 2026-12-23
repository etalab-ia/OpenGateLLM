from dataclasses import dataclass
import logging

from api.domain.organization import OrganizationAuthorization, OrganizationRepository
from api.domain.organization.entities import DEFAULT_ORGANIZATION_NAME, Organization
from api.domain.organization.errors import OrganizationAlreadyExistsError, OrganizationNotFoundError
from api.domain.plan import PlanRepository
from api.domain.plan.entities import Plan
from api.domain.plan.errors import PlanAlreadyExistsError, PlanNotFoundError
from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import DEFAULT_PROJECT_NAME, Project, ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError
from api.domain.role import PermissionRepository, RoleRepository
from api.domain.role.entities import PermissionType, Role
from api.domain.role.errors import RoleAlreadyExistsError, RoleNotFoundError
from api.domain.user import BootstrapAuthorization, UserPasswordEncoder, UserRepository
from api.domain.user.entities import User
from api.domain.user.errors import UserAlreadyExistsError, UserNotFoundError

logger = logging.getLogger(__name__)


@dataclass
class BootstrapAdminCommand:
    email: str
    password: str


@dataclass
class BootstrapAdminUseCaseSuccess:
    user_id: int
    email: str
    role_id: int


@dataclass
class BootstrapAdminUseCaseSkipped:
    user_id: int | None = None
    email: str | None = None
    role_id: int | None = None


type BootstrapAdminUseCaseResult = BootstrapAdminUseCaseSuccess | BootstrapAdminUseCaseSkipped


class BootstrapAdminUseCase:
    BOOTSTRAP_ADMIN_USER_NAME = "bootstrap_admin"
    BOOTSTRAP_ADMIN_ROLE_NAME = "bootstrap_admin"
    BOOTSTRAP_ADMIN_PLAN_NAME = "bootstrap_admin"

    def __init__(
        self,
        role_repository: RoleRepository,
        permission_repository: PermissionRepository,
        user_repository: UserRepository,
        organization_repository: OrganizationRepository,
        project_repository: ProjectRepository,
        project_user_repository: ProjectUserRepository,
        plan_repository: PlanRepository,
        user_password_encoder: UserPasswordEncoder,
        bootstrap_authorization: BootstrapAuthorization,
        organization_authorization: OrganizationAuthorization,
        project_authorization: ProjectAuthorization,
    ):
        self.role_repository = role_repository
        self.permission_repository = permission_repository
        self.user_repository = user_repository
        self.organization_repository = organization_repository
        self.project_repository = project_repository
        self.project_user_repository = project_user_repository
        self.plan_repository = plan_repository
        self.user_password_encoder = user_password_encoder
        self.bootstrap_authorization = bootstrap_authorization
        self.organization_authorization = organization_authorization
        self.project_authorization = project_authorization

    async def execute(self, command: BootstrapAdminCommand) -> BootstrapAdminUseCaseResult:
        result = await self.user_repository.get_first_admin_user()
        match result:
            case User() as user:
                await self.bootstrap_authorization.grant_platform_admin(user_id=user.id)
                return BootstrapAdminUseCaseSkipped(user_id=user.id, email=user.email, role_id=user.role_id)

        result = await self.role_repository.get_role_with_permissions_by_name(role_name=self.BOOTSTRAP_ADMIN_ROLE_NAME)
        match result:
            case Role() as role:
                if PermissionType.ADMIN not in role.permissions:
                    await self.permission_repository.create_permissions(role_id=role.id, permissions=[*role.permissions, PermissionType.ADMIN])
            case RoleNotFoundError():
                result = await self.role_repository.create_role(name=self.BOOTSTRAP_ADMIN_ROLE_NAME)
                match result:
                    case Role() as role:
                        await self.permission_repository.create_permissions(role_id=role.id, permissions=[PermissionType.ADMIN])
                    case RoleAlreadyExistsError():
                        return BootstrapAdminUseCaseSkipped()

        result = await self.user_repository.get_user_by_email(email=command.email)
        match result:
            case User() as user:
                if user.role_id != role.id:
                    await self.user_repository.update_user(user=user.model_copy(update={"role_id": role.id}))
            case UserNotFoundError():
                result = await self.organization_repository.get_organization_by_name(name=DEFAULT_ORGANIZATION_NAME)
                match result:
                    case Organization() as organization:
                        pass
                    case OrganizationNotFoundError():
                        result = await self.organization_repository.create_organization(name=DEFAULT_ORGANIZATION_NAME)
                        match result:
                            case Organization() as organization:
                                await self.organization_authorization.register_organization(organization_id=organization.id)
                            case OrganizationAlreadyExistsError():
                                return BootstrapAdminUseCaseSkipped()

                        result = await self.project_repository.create_project(
                            organization_id=organization.id, name=DEFAULT_PROJECT_NAME, default=True
                        )
                        match result:
                            case Project() as project:
                                await self.project_authorization.register_project(project_id=project.id, organization_id=project.organization_id)
                            case OrganizationNotFoundError():
                                return BootstrapAdminUseCaseSkipped()

                result = await self.plan_repository.get_plan_by_name(name=self.BOOTSTRAP_ADMIN_PLAN_NAME)
                match result:
                    case Plan() as plan:
                        pass
                    case PlanNotFoundError():
                        result = await self.plan_repository.create_plan(name=self.BOOTSTRAP_ADMIN_PLAN_NAME, policies=[])
                        match result:
                            case Plan() as plan:
                                pass
                            case PlanAlreadyExistsError():
                                return BootstrapAdminUseCaseSkipped()

                result = await self.user_repository.create_user(
                    email=command.email,
                    password=self.user_password_encoder.encode_password(password=command.password),
                    role_id=role.id,
                    plan_id=plan.id,
                    organization_id=organization.id,
                    name=self.BOOTSTRAP_ADMIN_USER_NAME,
                )
                match result:
                    case User() as user:
                        pass
                    case UserAlreadyExistsError():
                        return BootstrapAdminUseCaseSkipped()

                default_project = await self.project_repository.get_default_project(organization_id=organization.id)
                result = await self.project_user_repository.add_project_user(
                    project_id=default_project.id, user_id=user.id, role=ProjectUserRole.USER
                )
                match result:
                    case ProjectUser() as project_user:
                        await self.organization_authorization.add_organization_user(organization_id=organization.id, user_id=user.id)
                        await self.project_authorization.add_project_user(project_id=project_user.project_id, user_id=user.id)
                    case ProjectNotFoundError() | UserNotFoundError() | ProjectUserAlreadyExistsError():
                        return BootstrapAdminUseCaseSkipped()

        await self.bootstrap_authorization.grant_platform_admin(user_id=user.id)

        return BootstrapAdminUseCaseSuccess(user_id=user.id, email=user.email, role_id=role.id)
