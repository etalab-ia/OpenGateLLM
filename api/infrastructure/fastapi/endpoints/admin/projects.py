from fastapi import Body, Depends, Path, Query, Security

from api.dependencies import (
    create_project_user_use_case_factory,
    delete_project_use_case_factory,
    delete_project_user_use_case_factory,
    get_one_project_use_case_factory,
    get_project_users_use_case_factory,
    get_projects_use_case_factory,
    update_project_use_case_factory,
    update_project_user_use_case_factory,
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
from api.infrastructure.fastapi.endpoints.admin import router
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
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.fastapi.schemas.projects import (
    CreateProjectUserBody,
    ProjectResponse,
    ProjectsResponse,
    ProjectUserResponse,
    ProjectUsersResponse,
    UpdateProjectBody,
    UpdateProjectUserBody,
)
from api.use_cases.admin.projects import (
    CreateProjectUserCommand,
    CreateProjectUserUseCase,
    CreateProjectUserUseCaseSuccess,
    DeleteProjectCommand,
    DeleteProjectUseCase,
    DeleteProjectUseCaseSuccess,
    DeleteProjectUserCommand,
    DeleteProjectUserUseCase,
    DeleteProjectUserUseCaseSuccess,
    GetOneProjectCommand,
    GetOneProjectUseCase,
    GetOneProjectUseCaseSuccess,
    GetProjectsCommand,
    GetProjectsUseCase,
    GetProjectsUseCaseSuccess,
    GetProjectUsersCommand,
    GetProjectUsersUseCase,
    GetProjectUsersUseCaseSuccess,
    UpdateProjectCommand,
    UpdateProjectUseCase,
    UpdateProjectUseCaseSuccess,
    UpdateProjectUserCommand,
    UpdateProjectUserUseCase,
    UpdateProjectUserUseCaseSuccess,
)


@router.get(
    path=EndpointRoute.ADMIN_PROJECTS,
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([UnauthorizedActionHTTPException]),
)
async def get_projects(
    organization_id: int = Path(description="The ID of the organization whose projects to list."),
    offset: int = Query(default=0, ge=0, description="Number of projects to skip."),
    limit: int = Query(default=10, ge=1, le=100, description="Maximum number of projects to return."),
    sort_by: ProjectSortField = Query(default=ProjectSortField.ID, description="Field to sort by."),
    sort_order: SortOrder = Query(default=SortOrder.ASC, description="Sort order."),
    get_projects_use_case: GetProjectsUseCase = Depends(get_projects_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectsResponse:
    """
    List the projects of any organization.
    """

    command = GetProjectsCommand(
        authenticated_user_id=authenticated_user.id,
        organization_id=organization_id,
        offset=offset,
        limit=limit,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    result = await get_projects_use_case.execute(command)

    match result:
        case GetProjectsUseCaseSuccess(project_page=project_page):
            return ProjectsResponse(
                total=project_page.total,
                offset=offset,
                limit=limit,
                data=[ProjectResponse.model_validate(project, from_attributes=True) for project in project_page.data],
            )
        case UserCannotReadProjectsError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.get(
    path=EndpointRoute.ADMIN_PROJECTS + "/{project_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def get_project(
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


@router.patch(
    path=EndpointRoute.ADMIN_PROJECTS + "/{project_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def update_project(
    organization_id: int = Path(description="The ID of the organization the project belongs to."),
    project_id: int = Path(description="The ID of the project to update."),
    body: UpdateProjectBody = Body(description="The project update request."),
    update_project_use_case: UpdateProjectUseCase = Depends(update_project_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectResponse:
    """
    Update a project of any organization.
    """

    command = UpdateProjectCommand(
        authenticated_user_id=authenticated_user.id, organization_id=organization_id, project_id=project_id, name=body.name
    )
    result = await update_project_use_case.execute(command)

    match result:
        case UpdateProjectUseCaseSuccess(project=project):
            return ProjectResponse.model_validate(project, from_attributes=True)
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case UserCannotUpdateProjectError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.delete(
    path=EndpointRoute.ADMIN_PROJECTS + "/{project_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectNotFoundHTTPException, ProjectIsDefaultHTTPException, UnauthorizedActionHTTPException]),
)
async def delete_project(
    organization_id: int = Path(description="The ID of the organization the project belongs to."),
    project_id: int = Path(description="The ID of the project to delete."),
    delete_project_use_case: DeleteProjectUseCase = Depends(delete_project_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectResponse:
    """
    Delete a project of any organization.
    """

    command = DeleteProjectCommand(authenticated_user_id=authenticated_user.id, organization_id=organization_id, project_id=project_id)
    result = await delete_project_use_case.execute(command)

    match result:
        case DeleteProjectUseCaseSuccess(project=project):
            return ProjectResponse.model_validate(project, from_attributes=True)
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case ProjectIsDefaultError(id=default_project_id):
            raise ProjectIsDefaultHTTPException(default_project_id)
        case UserCannotDeleteProjectError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.get(
    path=EndpointRoute.ADMIN_PROJECT_USERS,
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def get_project_users(
    organization_id: int = Path(description="The ID of the organization the project belongs to."),
    project_id: int = Path(description="The ID of the project whose users to list."),
    offset: int = Query(default=0, ge=0, description="Number of users to skip."),
    limit: int = Query(default=10, ge=1, le=100, description="Maximum number of users to return."),
    get_project_users_use_case: GetProjectUsersUseCase = Depends(get_project_users_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectUsersResponse:
    """
    List the users of a project of any organization, with their role.
    """

    command = GetProjectUsersCommand(
        authenticated_user_id=authenticated_user.id, organization_id=organization_id, project_id=project_id, offset=offset, limit=limit
    )
    result = await get_project_users_use_case.execute(command)

    match result:
        case GetProjectUsersUseCaseSuccess(project_user_page=project_user_page):
            return ProjectUsersResponse(
                total=project_user_page.total,
                offset=offset,
                limit=limit,
                data=[ProjectUserResponse.model_validate(project_user, from_attributes=True) for project_user in project_user_page.data],
            )
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case UserCannotReadProjectUsersError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.post(
    path=EndpointRoute.ADMIN_PROJECT_USERS,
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
async def create_project_user(
    organization_id: int = Path(description="The ID of the organization the project belongs to."),
    project_id: int = Path(description="The ID of the project to add the user to."),
    body: CreateProjectUserBody = Body(description="The user to add and their role."),
    create_project_user_use_case: CreateProjectUserUseCase = Depends(create_project_user_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectUserResponse:
    """
    Add a user to a project of any organization, with a role.
    """

    command = CreateProjectUserCommand(
        authenticated_user_id=authenticated_user.id, organization_id=organization_id, project_id=project_id, user_id=body.user_id, role=body.role
    )
    result = await create_project_user_use_case.execute(command)

    match result:
        case CreateProjectUserUseCaseSuccess(project_user=project_user):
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
    path=EndpointRoute.ADMIN_PROJECT_USERS + "/{user_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([ProjectNotFoundHTTPException, ProjectUserNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def update_project_user(
    organization_id: int = Path(description="The ID of the organization the project belongs to."),
    project_id: int = Path(description="The ID of the project."),
    user_id: int = Path(description="The ID of the user whose role to change."),
    body: UpdateProjectUserBody = Body(description="The new role of the user."),
    update_project_user_use_case: UpdateProjectUserUseCase = Depends(update_project_user_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectUserResponse:
    """
    Change the role of a user in a project of any organization.
    """

    command = UpdateProjectUserCommand(
        authenticated_user_id=authenticated_user.id, organization_id=organization_id, project_id=project_id, user_id=user_id, role=body.role
    )
    result = await update_project_user_use_case.execute(command)

    match result:
        case UpdateProjectUserUseCaseSuccess(project_user=project_user):
            return ProjectUserResponse.model_validate(project_user, from_attributes=True)
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case ProjectUserNotFoundError(project_id=user_project_id, user_id=not_found_user_id):
            raise ProjectUserNotFoundHTTPException(project_id=user_project_id, user_id=not_found_user_id)
        case UserCannotUpdateProjectUserError(user_id=authenticated_user_id):
            raise UnauthorizedActionHTTPException(authenticated_user_id)


@router.delete(
    path=EndpointRoute.ADMIN_PROJECT_USERS + "/{user_id}",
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
async def delete_project_user(
    organization_id: int = Path(description="The ID of the organization the project belongs to."),
    project_id: int = Path(description="The ID of the project."),
    user_id: int = Path(description="The ID of the user to remove from the project."),
    delete_project_user_use_case: DeleteProjectUserUseCase = Depends(delete_project_user_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> ProjectUserResponse:
    """
    Remove a user from a project of any organization.
    """

    command = DeleteProjectUserCommand(
        authenticated_user_id=authenticated_user.id, organization_id=organization_id, project_id=project_id, user_id=user_id
    )
    result = await delete_project_user_use_case.execute(command)

    match result:
        case DeleteProjectUserUseCaseSuccess(project_user=project_user):
            return ProjectUserResponse.model_validate(project_user, from_attributes=True)
        case ProjectNotFoundError(id=not_found_project_id):
            raise ProjectNotFoundHTTPException(not_found_project_id)
        case ProjectUserNotFoundError(project_id=user_project_id, user_id=not_found_user_id):
            raise ProjectUserNotFoundHTTPException(project_id=user_project_id, user_id=not_found_user_id)
        case UserNotRemovableFromDefaultProjectError(user_id=default_project_user_id, project_id=default_project_id):
            raise UserNotRemovableFromDefaultProjectHTTPException(user_id=default_project_user_id, project_id=default_project_id)
        case UserCannotDeleteProjectUserError(user_id=authenticated_user_id):
            raise UnauthorizedActionHTTPException(authenticated_user_id)
