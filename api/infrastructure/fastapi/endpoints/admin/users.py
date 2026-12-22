from typing import assert_never

from fastapi import Body, Depends, Path, Query, Security

from api.dependencies import (
    create_user_use_case_factory,
    delete_user_use_case_factory,
    get_one_user_use_case_factory,
    get_users_use_case_factory,
    update_user_use_case_factory,
)
from api.domain import SortOrder
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.plan.errors import PlanNotFoundError
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError
from api.domain.role.errors import RoleNotFoundError
from api.domain.user.entities import UserPriority, UserSortField
from api.domain.user.errors import (
    IncorrectCurrentPasswordError,
    UserAlreadyExistsError,
    UserCannotCreateUserError,
    UserCannotDeleteUserError,
    UserCannotReadUserError,
    UserCannotReadUsersError,
    UserCannotUpdateUserError,
    UserHasProvidersError,
    UserHasRoutersError,
    UserNotFoundError,
)
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.dependencies import get_authenticated_user
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.admin import router
from api.infrastructure.fastapi.endpoints.exceptions import (
    InvalidCurrentPasswordHTTPException,
    OrganizationNotFoundHTTPException,
    PlanNotFoundHTTPException,
    ProjectNotFoundHTTPException,
    ProjectUserAlreadyExistsHTTPException,
    RoleNotFoundHTTPException,
    UnauthorizedActionHTTPException,
    UserAlreadyExistsHTTPException,
    UserHasProvidersHTTPException,
    UserHasRoutersHTTPException,
    UserNotFoundHTTPException,
)
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.fastapi.schemas.admin.users import CreateUserBody, UserResponse, UsersResponse, UserUpdateRequest
from api.use_cases.admin.users import (
    CreateUserCommand,
    CreateUserUseCase,
    CreateUserUseCaseSuccess,
    DeleteUserCommand,
    DeleteUserUseCase,
    DeleteUserUseCaseSuccess,
    GetOneUserCommand,
    GetOneUserUseCase,
    GetOneUserUseCaseSuccess,
    GetUsersCommand,
    GetUsersUseCase,
    GetUsersUseCaseSuccess,
    UpdateUserCommand,
    UpdateUserUseCase,
    UpdateUserUseCaseSuccess,
)


@router.post(
    path=EndpointRoute.ADMIN_USERS,
    dependencies=[Security(dependency=AccessController())],
    status_code=201,
    responses=get_documentation_responses(
        [
            UserAlreadyExistsHTTPException,
            RoleNotFoundHTTPException,
            PlanNotFoundHTTPException,
            OrganizationNotFoundHTTPException,
            ProjectNotFoundHTTPException,
            UserNotFoundHTTPException,
            ProjectUserAlreadyExistsHTTPException,
            UnauthorizedActionHTTPException,
        ]
    ),
)
async def create_user(
    body: CreateUserBody = Body(description="The user creation request."),
    create_user_use_case: CreateUserUseCase = Depends(create_user_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> UserResponse:
    command = CreateUserCommand(
        authenticated_user_id=authenticated_user.id,
        email=body.email,
        password=body.password,
        role_id=body.role_id,
        plan_id=body.plan_id,
        name=body.name,
        organization_id=body.organization_id,
        expires=body.expires,
        priority=UserPriority(body.priority),
    )
    result = await create_user_use_case.execute(command)

    match result:
        case CreateUserUseCaseSuccess(user=user):
            return UserResponse.model_validate(user, from_attributes=True)
        case UserAlreadyExistsError(email=email):
            raise UserAlreadyExistsHTTPException(email)
        case RoleNotFoundError(id=role_id):
            raise RoleNotFoundHTTPException(role_id)
        case PlanNotFoundError(id=plan_id):
            raise PlanNotFoundHTTPException(plan_id)
        case OrganizationNotFoundError(id=organization_id):
            raise OrganizationNotFoundHTTPException(organization_id)
        case ProjectNotFoundError(id=project_id):
            raise ProjectNotFoundHTTPException(project_id)
        case UserNotFoundError(id=user_id):
            raise UserNotFoundHTTPException(user_id=user_id)
        case ProjectUserAlreadyExistsError(project_id=project_id, user_id=user_id):
            raise ProjectUserAlreadyExistsHTTPException(project_id=project_id, user_id=user_id)
        case UserCannotCreateUserError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.get(
    path=EndpointRoute.ADMIN_USERS + "/{user_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([UserNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def get_user(
    user_id: int = Path(description="The ID of the user to get."),
    get_one_user_use_case: GetOneUserUseCase = Depends(get_one_user_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> UserResponse:
    command = GetOneUserCommand(authenticated_user_id=authenticated_user.id, user_id=user_id)
    result = await get_one_user_use_case.execute(command)
    match result:
        case GetOneUserUseCaseSuccess(user=returned_user):
            return UserResponse.model_validate(returned_user, from_attributes=True)
        case UserNotFoundError(id=not_found_id):
            raise UserNotFoundHTTPException(user_id=not_found_id)
        case UserCannotReadUserError(user_id=authenticated_user_id):
            raise UnauthorizedActionHTTPException(authenticated_user_id)
        case _ as unreachable:
            assert_never(unreachable)


@router.get(
    path=EndpointRoute.ADMIN_USERS,
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([UnauthorizedActionHTTPException]),
)
async def get_users(
    role_id: int | None = Query(default=None, description="The ID of the role to filter the users by."),
    plan_id: int | None = Query(default=None, description="The ID of the plan to filter the users by."),
    organization_id: int | None = Query(default=None, description="The ID of the organization to filter the users by."),
    email: str | None = Query(default=None, description="Email substring to filter the users by."),
    role_name: str | None = Query(default=None, description="Case-insensitive role name substring to filter the users by."),
    organization_name: str | None = Query(default=None, description="Case-insensitive organization name substring to filter the users by."),
    offset: int = Query(default=0, ge=0, description="Number of users to skip."),
    limit: int = Query(default=10, ge=1, le=100, description="Maximum number of users to return."),
    sort_by: UserSortField = Query(default=UserSortField.ID, description="Field to sort by."),
    sort_order: SortOrder = Query(default=SortOrder.ASC, description="Sort order."),
    get_users_use_case: GetUsersUseCase = Depends(get_users_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> UsersResponse:
    command = GetUsersCommand(
        authenticated_user_id=authenticated_user.id,
        role_id=role_id,
        plan_id=plan_id,
        organization_id=organization_id,
        email=email,
        role_name=role_name,
        organization_name=organization_name,
        offset=offset,
        limit=limit,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    result = await get_users_use_case.execute(command)
    match result:
        case GetUsersUseCaseSuccess(user_page=user_page):
            return UsersResponse(
                total=user_page.total,
                offset=offset,
                limit=limit,
                data=[UserResponse.model_validate(r, from_attributes=True) for r in user_page.data],
            )
        case UserCannotReadUsersError(user_id=authenticated_user_id):
            raise UnauthorizedActionHTTPException(authenticated_user_id)
        case _ as unreachable:
            assert_never(unreachable)


@router.delete(
    path=EndpointRoute.ADMIN_USERS + "/{user_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses(
        [
            UserNotFoundHTTPException,
            UserHasRoutersHTTPException,
            UserHasProvidersHTTPException,
            UnauthorizedActionHTTPException,
        ]
    ),
)
async def delete_user(
    user_id: int = Path(description="The ID of the user to delete."),
    delete_user_use_case: DeleteUserUseCase = Depends(delete_user_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> UserResponse:
    command = DeleteUserCommand(authenticated_user_id=authenticated_user.id, user_id=user_id)
    result = await delete_user_use_case.execute(command)
    match result:
        case DeleteUserUseCaseSuccess(user=user):
            return UserResponse.model_validate(user, from_attributes=True)
        case UserNotFoundError(id=not_found_id):
            raise UserNotFoundHTTPException(user_id=not_found_id)
        case UserHasRoutersError(id=user_id):
            raise UserHasRoutersHTTPException(user_id=user_id)
        case UserHasProvidersError(id=user_id):
            raise UserHasProvidersHTTPException(user_id=user_id)
        case UserCannotDeleteUserError(user_id=authenticated_user_id):
            raise UnauthorizedActionHTTPException(authenticated_user_id)
        case _ as unreachable:
            assert_never(unreachable)


@router.patch(
    path=EndpointRoute.ADMIN_USERS + "/{user_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses(
        [
            UserNotFoundHTTPException,
            UserAlreadyExistsHTTPException,
            RoleNotFoundHTTPException,
            PlanNotFoundHTTPException,
            OrganizationNotFoundHTTPException,
            InvalidCurrentPasswordHTTPException,
            ProjectNotFoundHTTPException,
            ProjectUserAlreadyExistsHTTPException,
            UnauthorizedActionHTTPException,
        ]
    ),
)
async def update_user(
    user_id: int = Path(description="The ID of the user to update."),
    body: UserUpdateRequest = Body(description="The user update request."),
    update_user_use_case: UpdateUserUseCase = Depends(update_user_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> UserResponse:
    command = UpdateUserCommand(
        authenticated_user_id=authenticated_user.id,
        user_id=user_id,
        email=body.email,
        name=body.name,
        current_password=body.current_password,
        new_password=body.password,
        role_id=body.role_id,
        plan_id=body.plan_id,
        organization_id=body.organization_id,
        expires=body.expires,
        priority=UserPriority(body.priority),
    )
    result = await update_user_use_case.execute(command)
    match result:
        case UpdateUserUseCaseSuccess(user=user):
            return UserResponse.model_validate(user, from_attributes=True)
        case UserNotFoundError(id=not_found_id):
            raise UserNotFoundHTTPException(user_id=not_found_id)
        case UserAlreadyExistsError(email=email):
            raise UserAlreadyExistsHTTPException(email=email)
        case RoleNotFoundError(id=role_id):
            raise RoleNotFoundHTTPException(role_id)
        case PlanNotFoundError(id=plan_id):
            raise PlanNotFoundHTTPException(plan_id)
        case OrganizationNotFoundError(id=organization_id):
            raise OrganizationNotFoundHTTPException(organization_id)
        case IncorrectCurrentPasswordError():
            raise InvalidCurrentPasswordHTTPException()
        case UserCannotUpdateUserError(user_id=authenticated_user_id):
            raise UnauthorizedActionHTTPException(authenticated_user_id)
        case ProjectNotFoundError(id=project_id):
            raise ProjectNotFoundHTTPException(project_id)
        case ProjectUserAlreadyExistsError(project_id=project_id, user_id=user_id):
            raise ProjectUserAlreadyExistsHTTPException(project_id=project_id, user_id=user_id)
        case _ as unreachable:
            assert_never(unreachable)
