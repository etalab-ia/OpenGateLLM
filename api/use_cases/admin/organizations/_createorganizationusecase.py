from dataclasses import dataclass

from api.domain.organization import OrganizationAuthorization, OrganizationRepository
from api.domain.organization.entities import Organization
from api.domain.organization.errors import OrganizationAlreadyExistsError, OrganizationNotFoundError, UserCannotCreateOrganizationError
from api.domain.project import ProjectAuthorization, ProjectRepository
from api.domain.project.entities import DEFAULT_PROJECT_NAME, Project


@dataclass
class CreateOrganizationCommand:
    authenticated_user_id: int
    name: str


@dataclass
class CreateOrganizationUseCaseSuccess:
    organization: Organization


type CreateOrganizationUseCaseResult = (
    CreateOrganizationUseCaseSuccess | OrganizationAlreadyExistsError | OrganizationNotFoundError | UserCannotCreateOrganizationError
)


class CreateOrganizationUseCase:
    def __init__(
        self,
        organization_repository: OrganizationRepository,
        organization_authorization: OrganizationAuthorization,
        project_repository: ProjectRepository,
        project_authorization: ProjectAuthorization,
    ):
        self.organization_repository = organization_repository
        self.organization_authorization = organization_authorization
        self.project_repository = project_repository
        self.project_authorization = project_authorization

    async def execute(self, command: CreateOrganizationCommand) -> CreateOrganizationUseCaseResult:
        is_authorized = await self.organization_authorization.can_create_organization(user_id=command.authenticated_user_id)

        if not is_authorized:
            return UserCannotCreateOrganizationError(user_id=command.authenticated_user_id)

        result = await self.organization_repository.create_organization(name=command.name)

        match result:
            case Organization() as organization:
                await self.organization_authorization.register_organization(organization_id=organization.id)
            case error:
                return error

        result = await self.project_repository.create_project(organization_id=organization.id, name=DEFAULT_PROJECT_NAME, default=True)

        match result:
            case Project() as project:
                await self.project_authorization.register_project(project_id=project.id, organization_id=project.organization_id)
            case OrganizationNotFoundError() as error:
                return error

        return CreateOrganizationUseCaseSuccess(organization=organization)
