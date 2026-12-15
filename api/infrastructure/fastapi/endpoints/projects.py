from fastapi import APIRouter, Depends, Path, Security

from api.dependencies import get_my_project_use_case_factory
from api.domain.project.errors import ProjectNotFoundError, UserCannotReadProjectError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.dependencies import get_authenticated_user
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.exceptions import ProjectNotFoundHTTPException, UnauthorizedActionHTTPException
from api.infrastructure.fastapi.routes import EndpointRoute, RouterName
from api.infrastructure.fastapi.schemas.projects import ProjectResponse
from api.use_cases.organizations import GetMyProjectCommand, GetMyProjectUseCase, GetMyProjectUseCaseSuccess

router = APIRouter(prefix="/v1", tags=[RouterName.PROJECTS.title()])


@router.get(
    path=EndpointRoute.PROJECTS + "/{project_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def get_project(
    project_id: int = Path(description="The ID of the project to get."),
    get_my_project_use_case: GetMyProjectUseCase = Depends(get_my_project_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectResponse:
    """
    Get a project of an organization the user belongs to.
    """

    command = GetMyProjectCommand(authenticated_user_id=authenticated_user.id, project_id=project_id)
    result = await get_my_project_use_case.execute(command)

    match result:
        case GetMyProjectUseCaseSuccess(project=project):
            return ProjectResponse.model_validate(project, from_attributes=True)
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case UserCannotReadProjectError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)
