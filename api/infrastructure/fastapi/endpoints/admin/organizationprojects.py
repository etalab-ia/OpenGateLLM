from fastapi import Depends, Path, Security

from api.dependencies import get_one_project_use_case_factory
from api.domain.project.errors import ProjectNotFoundError, UserCannotReadProjectError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.dependencies import get_authenticated_user
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.admin import router
from api.infrastructure.fastapi.endpoints.exceptions import ProjectNotFoundHTTPException, UnauthorizedActionHTTPException
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.fastapi.schemas.organizations import ProjectResponse
from api.use_cases.admin.projects import GetOneProjectCommand, GetOneProjectUseCase, GetOneProjectUseCaseSuccess


@router.get(
    path=EndpointRoute.ADMIN_ORGANIZATION_PROJECTS + "/{project_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def get_organization_project(
    organization_id: int = Path(description="The ID of the organization the project belongs to."),
    project_id: int = Path(description="The ID of the project to get."),
    get_one_project_use_case: GetOneProjectUseCase = Depends(get_one_project_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectResponse:
    """
    Get a project of any organization.
    """

    command = GetOneProjectCommand(authenticated_user_id=authenticated_user.id, organization_id=organization_id, project_id=project_id)
    result = await get_one_project_use_case.execute(command)

    match result:
        case GetOneProjectUseCaseSuccess(project=project):
            return ProjectResponse.model_validate(project, from_attributes=True)
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case UserCannotReadProjectError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)
