from fastapi import APIRouter, Depends, Path, Query, Security

from api.dependencies import get_my_project_use_case_factory, get_my_project_users_use_case_factory, get_my_projects_use_case_factory
from api.domain import SortOrder
from api.domain.project.entities import ProjectSortField
from api.domain.project.errors import ProjectNotFoundError, UserCannotReadProjectError, UserCannotReadProjectsError, UserCannotReadProjectUsersError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.dependencies import get_authenticated_user
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.exceptions import ProjectNotFoundHTTPException, UnauthorizedActionHTTPException
from api.infrastructure.fastapi.routes import EndpointRoute, RouterName
from api.infrastructure.fastapi.schemas.projects import ProjectResponse, ProjectsResponse, ProjectUserResponse, ProjectUsersResponse
from api.use_cases.organizations import (
    GetMyProjectCommand,
    GetMyProjectsCommand,
    GetMyProjectsUseCase,
    GetMyProjectsUseCaseSuccess,
    GetMyProjectUseCase,
    GetMyProjectUseCaseSuccess,
    GetMyProjectUsersCommand,
    GetMyProjectUsersUseCase,
    GetMyProjectUsersUseCaseSuccess,
)

router = APIRouter(prefix="/v1", tags=[RouterName.PROJECTS.title()])


@router.get(
    path=EndpointRoute.PROJECTS,
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([UnauthorizedActionHTTPException]),
)
async def get_my_projects(
    offset: int = Query(default=0, ge=0, description="Number of projects to skip."),
    limit: int = Query(default=10, ge=1, le=100, description="Maximum number of projects to return."),
    sort_by: ProjectSortField = Query(default=ProjectSortField.ID, description="Field to sort by."),
    sort_order: SortOrder = Query(default=SortOrder.ASC, description="Sort order."),
    get_my_projects_use_case: GetMyProjectsUseCase = Depends(get_my_projects_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectsResponse:
    """
    List the projects of the organizations the user belongs to.
    """

    command = GetMyProjectsCommand(
        authenticated_user_id=authenticated_user.id,
        organization_id=authenticated_user.organization_id,
        offset=offset,
        limit=limit,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    result = await get_my_projects_use_case.execute(command)

    match result:
        case GetMyProjectsUseCaseSuccess(project_page=project_page):
            return ProjectsResponse(
                total=project_page.total,
                offset=offset,
                limit=limit,
                data=[ProjectResponse.model_validate(project, from_attributes=True) for project in project_page.data],
            )
        case UserCannotReadProjectsError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.get(
    path=EndpointRoute.PROJECTS + "/{project_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def get_my_project(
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


@router.get(
    path=EndpointRoute.PROJECT_USERS,
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([UnauthorizedActionHTTPException]),
)
async def get_my_project_users(
    project_id: int = Path(description="The ID of the project whose users to list."),
    offset: int = Query(default=0, ge=0, description="Number of users to skip."),
    limit: int = Query(default=10, ge=1, le=100, description="Maximum number of users to return."),
    get_my_project_users_use_case: GetMyProjectUsersUseCase = Depends(get_my_project_users_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectUsersResponse:
    """
    List the users of a project the user belongs to, with their role.
    """

    command = GetMyProjectUsersCommand(authenticated_user_id=authenticated_user.id, project_id=project_id, offset=offset, limit=limit)
    result = await get_my_project_users_use_case.execute(command)

    match result:
        case GetMyProjectUsersUseCaseSuccess(project_user_page=project_user_page):
            return ProjectUsersResponse(
                total=project_user_page.total,
                offset=offset,
                limit=limit,
                data=[ProjectUserResponse.model_validate(project_user, from_attributes=True) for project_user in project_user_page.data],
            )
        case UserCannotReadProjectUsersError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)
