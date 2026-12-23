from fastapi import APIRouter, Body, Depends, Path, Query, Security

from api.dependencies import (
    create_my_project_user_use_case_factory,
    delete_my_project_use_case_factory,
    delete_my_project_user_use_case_factory,
    get_my_project_use_case_factory,
    get_my_project_users_use_case_factory,
    get_my_projects_use_case_factory,
    update_my_project_use_case_factory,
    update_my_project_user_use_case_factory,
)
from api.domain import SortOrder
from api.domain.project.entities import ProjectSortField
from api.domain.project.errors import (
    ProjectIsDefaultError,
    ProjectNotFoundError,
    ProjectUserAlreadyExistsError,
    ProjectUserNotFoundError,
    UserCannotCreateProjectUserError,
    UserCannotDeleteProjectError,
    UserCannotDeleteProjectUserError,
    UserCannotReadProjectError,
    UserCannotReadProjectsError,
    UserCannotReadProjectUsersError,
    UserCannotUpdateProjectError,
    UserCannotUpdateProjectUserError,
    UserNotInProjectOrganizationError,
    UserNotRemovableFromDefaultProjectError,
)
from api.domain.user.errors import UserNotFoundError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.dependencies import get_authenticated_user
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.exceptions import (
    ProjectIsDefaultHTTPException,
    ProjectNotFoundHTTPException,
    ProjectUserAlreadyExistsHTTPException,
    ProjectUserNotFoundHTTPException,
    UnauthorizedActionHTTPException,
    UserNotFoundHTTPException,
    UserNotInProjectOrganizationHTTPException,
    UserNotRemovableFromDefaultProjectHTTPException,
)
from api.infrastructure.fastapi.routes import EndpointRoute, RouterName
from api.infrastructure.fastapi.schemas.projects import (
    CreateProjectUserBody,
    ProjectResponse,
    ProjectsResponse,
    ProjectUserResponse,
    ProjectUsersResponse,
    UpdateProjectBody,
    UpdateProjectUserBody,
)
from api.use_cases.organizations import (
    CreateMyProjectUserCommand,
    CreateMyProjectUserUseCase,
    CreateMyProjectUserUseCaseSuccess,
    DeleteMyProjectCommand,
    DeleteMyProjectUseCase,
    DeleteMyProjectUseCaseSuccess,
    DeleteMyProjectUserCommand,
    DeleteMyProjectUserUseCase,
    DeleteMyProjectUserUseCaseSuccess,
    GetMyProjectCommand,
    GetMyProjectsCommand,
    GetMyProjectsUseCase,
    GetMyProjectsUseCaseSuccess,
    GetMyProjectUseCase,
    GetMyProjectUseCaseSuccess,
    GetMyProjectUsersCommand,
    GetMyProjectUsersUseCase,
    GetMyProjectUsersUseCaseSuccess,
    UpdateMyProjectCommand,
    UpdateMyProjectUseCase,
    UpdateMyProjectUseCaseSuccess,
    UpdateMyProjectUserCommand,
    UpdateMyProjectUserUseCase,
    UpdateMyProjectUserUseCaseSuccess,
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


@router.patch(
    path=EndpointRoute.PROJECTS + "/{project_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def update_my_project(
    project_id: int = Path(description="The ID of the project to update."),
    body: UpdateProjectBody = Body(description="The project update request."),
    update_my_project_use_case: UpdateMyProjectUseCase = Depends(update_my_project_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectResponse:
    """
    Update a project the user is an admin of, directly or as an admin of its organization.
    """

    command = UpdateMyProjectCommand(authenticated_user_id=authenticated_user.id, project_id=project_id, name=body.name)
    result = await update_my_project_use_case.execute(command)

    match result:
        case UpdateMyProjectUseCaseSuccess(project=project):
            return ProjectResponse.model_validate(project, from_attributes=True)
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case UserCannotUpdateProjectError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.delete(
    path=EndpointRoute.PROJECTS + "/{project_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectNotFoundHTTPException, ProjectIsDefaultHTTPException, UnauthorizedActionHTTPException]),
)
async def delete_my_project(
    project_id: int = Path(description="The ID of the project to delete."),
    delete_my_project_use_case: DeleteMyProjectUseCase = Depends(delete_my_project_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectResponse:
    """
    Delete a project the user is an admin of, directly or as an admin of its organization.
    """

    command = DeleteMyProjectCommand(authenticated_user_id=authenticated_user.id, project_id=project_id)
    result = await delete_my_project_use_case.execute(command)

    match result:
        case DeleteMyProjectUseCaseSuccess(project=project):
            return ProjectResponse.model_validate(project, from_attributes=True)
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case ProjectIsDefaultError(id=default_project_id):
            raise ProjectIsDefaultHTTPException(default_project_id)
        case UserCannotDeleteProjectError(user_id=user_id):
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


@router.post(
    path=EndpointRoute.PROJECT_USERS,
    dependencies=[Security(dependency=AccessController())],
    status_code=201,
    responses=get_documentation_responses(
        [
            ProjectNotFoundHTTPException,
            UserNotFoundHTTPException,
            UserNotInProjectOrganizationHTTPException,
            ProjectUserAlreadyExistsHTTPException,
            UnauthorizedActionHTTPException,
        ]
    ),
)
async def create_my_project_user(
    project_id: int = Path(description="The ID of the project to add the user to."),
    body: CreateProjectUserBody = Body(description="The user to add and their role."),
    create_my_project_user_use_case: CreateMyProjectUserUseCase = Depends(create_my_project_user_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectUserResponse:
    """
    Add a user to a project the user is an admin of, directly or as an admin of its organization, with a role.
    """

    command = CreateMyProjectUserCommand(authenticated_user_id=authenticated_user.id, project_id=project_id, user_id=body.user_id, role=body.role)
    result = await create_my_project_user_use_case.execute(command)

    match result:
        case CreateMyProjectUserUseCaseSuccess(project_user=project_user):
            return ProjectUserResponse.model_validate(project_user, from_attributes=True)
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case UserNotFoundError(id=not_found_user_id):
            raise UserNotFoundHTTPException(user_id=not_found_user_id)
        case UserNotInProjectOrganizationError(user_id=other_organization_user_id, project_id=target_project_id):
            raise UserNotInProjectOrganizationHTTPException(user_id=other_organization_user_id, project_id=target_project_id)
        case ProjectUserAlreadyExistsError(project_id=existing_project_id, user_id=existing_user_id):
            raise ProjectUserAlreadyExistsHTTPException(project_id=existing_project_id, user_id=existing_user_id)
        case UserCannotCreateProjectUserError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.patch(
    path=EndpointRoute.PROJECT_USERS + "/{user_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectUserNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def update_my_project_user(
    project_id: int = Path(description="The ID of the project."),
    user_id: int = Path(description="The ID of the user whose role to change."),
    body: UpdateProjectUserBody = Body(description="The new role of the user."),
    update_my_project_user_use_case: UpdateMyProjectUserUseCase = Depends(update_my_project_user_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectUserResponse:
    """
    Change the role of a user in a project the user is an admin of, directly or as an admin of its organization.
    """

    command = UpdateMyProjectUserCommand(authenticated_user_id=authenticated_user.id, project_id=project_id, user_id=user_id, role=body.role)
    result = await update_my_project_user_use_case.execute(command)

    match result:
        case UpdateMyProjectUserUseCaseSuccess(project_user=project_user):
            return ProjectUserResponse.model_validate(project_user, from_attributes=True)
        case ProjectUserNotFoundError(project_id=user_project_id, user_id=not_found_user_id):
            raise ProjectUserNotFoundHTTPException(project_id=user_project_id, user_id=not_found_user_id)
        case UserCannotUpdateProjectUserError(user_id=authenticated_user_id):
            raise UnauthorizedActionHTTPException(authenticated_user_id)


@router.delete(
    path=EndpointRoute.PROJECT_USERS + "/{user_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses(
        [
            ProjectNotFoundHTTPException,
            ProjectUserNotFoundHTTPException,
            UserNotRemovableFromDefaultProjectHTTPException,
            UnauthorizedActionHTTPException,
        ]
    ),
)
async def delete_my_project_user(
    project_id: int = Path(description="The ID of the project."),
    user_id: int = Path(description="The ID of the user to remove from the project."),
    delete_my_project_user_use_case: DeleteMyProjectUserUseCase = Depends(delete_my_project_user_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectUserResponse:
    """
    Remove a user from a project the user is an admin of, directly or as an admin of its organization.
    """

    command = DeleteMyProjectUserCommand(authenticated_user_id=authenticated_user.id, project_id=project_id, user_id=user_id)
    result = await delete_my_project_user_use_case.execute(command)

    match result:
        case DeleteMyProjectUserUseCaseSuccess(project_user=project_user):
            return ProjectUserResponse.model_validate(project_user, from_attributes=True)
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case ProjectUserNotFoundError(project_id=user_project_id, user_id=not_found_user_id):
            raise ProjectUserNotFoundHTTPException(project_id=user_project_id, user_id=not_found_user_id)
        case UserNotRemovableFromDefaultProjectError(user_id=default_project_user_id, project_id=default_project_id):
            raise UserNotRemovableFromDefaultProjectHTTPException(user_id=default_project_user_id, project_id=default_project_id)
        case UserCannotDeleteProjectUserError(user_id=authenticated_user_id):
            raise UnauthorizedActionHTTPException(authenticated_user_id)
