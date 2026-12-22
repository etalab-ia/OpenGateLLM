from fastapi import Body, Depends, Path, Query, Security

from api.dependencies import (
    create_plan_use_case_factory,
    delete_plan_use_case_factory,
    get_one_plan_use_case_factory,
    get_plans_use_case_factory,
    update_plan_use_case_factory,
)
from api.domain import SortField, SortOrder
from api.domain.plan.entities import PlanPolicy
from api.domain.plan.errors import (
    PlanAlreadyExistsError,
    PlanHasUsersError,
    PlanNotFoundError,
    UserCannotCreatePlanError,
    UserCannotDeletePlanError,
    UserCannotReadPlanError,
    UserCannotReadPlansError,
    UserCannotUpdatePlanError,
)
from api.domain.router.errors import RouterNotFoundError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.dependencies import get_authenticated_user
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.admin import router
from api.infrastructure.fastapi.endpoints.exceptions import (
    PlanAlreadyExistsHTTPException,
    PlanHasUsersHTTPException,
    PlanNotFoundHTTPException,
    RouterNotFoundHTTPException,
    UnauthorizedActionHTTPException,
)
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.fastapi.schemas.admin.plans import CreatePlanBody, PlanResponse, PlansResponse, UpdatePlanBody
from api.use_cases.admin.plans import (
    CreatePlanCommand,
    CreatePlanUseCase,
    CreatePlanUseCaseSuccess,
    DeletePlanCommand,
    DeletePlanUseCase,
    DeletePlanUseCaseSuccess,
    GetOnePlanCommand,
    GetOnePlanUseCase,
    GetOnePlanUseCaseSuccess,
    GetPlansCommand,
    GetPlansUseCase,
    GetPlansUseCaseSuccess,
    UpdatePlanCommand,
    UpdatePlanUseCase,
    UpdatePlanUseCaseSuccess,
)


@router.post(
    path=EndpointRoute.ADMIN_PLANS,
    dependencies=[Security(dependency=AccessController())],
    status_code=201,
    responses=get_documentation_responses([PlanAlreadyExistsHTTPException, RouterNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def create_plan(
    body: CreatePlanBody = Body(description="The plan creation request."),
    create_plan_use_case: CreatePlanUseCase = Depends(create_plan_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> PlanResponse:
    command = CreatePlanCommand(
        authenticated_user_id=authenticated_user.id,
        name=body.name,
        policies=[PlanPolicy.model_validate(policy.model_dump()) for policy in body.policies],
    )
    result = await create_plan_use_case.execute(command)

    match result:
        case CreatePlanUseCaseSuccess(plan=plan):
            return PlanResponse.model_validate(plan, from_attributes=True)
        case PlanAlreadyExistsError(name=name):
            raise PlanAlreadyExistsHTTPException(name)
        case RouterNotFoundError(id=router_id):
            raise RouterNotFoundHTTPException(router_id=router_id)
        case UserCannotCreatePlanError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.get(
    path=EndpointRoute.ADMIN_PLANS,
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([UnauthorizedActionHTTPException]),
)
async def get_plans(
    offset: int = Query(default=0, ge=0, description="Number of plans to skip."),
    limit: int = Query(default=10, ge=1, le=100, description="Maximum number of plans to return."),
    sort_by: SortField = Query(default=SortField.ID, description="Field to sort by."),
    sort_order: SortOrder = Query(default=SortOrder.ASC, description="Sort order."),
    get_plans_use_case: GetPlansUseCase = Depends(get_plans_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> PlansResponse:
    command = GetPlansCommand(
        authenticated_user_id=authenticated_user.id,
        offset=offset,
        limit=limit,
        sort_by=sort_by,
        sort_order=sort_order,
    )
    result = await get_plans_use_case.execute(command)

    match result:
        case GetPlansUseCaseSuccess(plan_page=plan_page):
            return PlansResponse(
                total=plan_page.total,
                offset=offset,
                limit=limit,
                data=[PlanResponse.model_validate(plan, from_attributes=True) for plan in plan_page.data],
            )
        case UserCannotReadPlansError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.get(
    path=EndpointRoute.ADMIN_PLANS + "/{plan_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([PlanNotFoundHTTPException, UnauthorizedActionHTTPException]),
)
async def get_plan(
    plan_id: int = Path(description="The ID of the plan to get."),
    get_one_plan_use_case: GetOnePlanUseCase = Depends(get_one_plan_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> PlanResponse:
    command = GetOnePlanCommand(authenticated_user_id=authenticated_user.id, plan_id=plan_id)
    result = await get_one_plan_use_case.execute(command)

    match result:
        case GetOnePlanUseCaseSuccess(plan=plan):
            return PlanResponse.model_validate(plan, from_attributes=True)
        case PlanNotFoundError(id=plan_id):
            raise PlanNotFoundHTTPException(plan_id)
        case UserCannotReadPlanError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.patch(
    path=EndpointRoute.ADMIN_PLANS + "/{plan_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses(
        [PlanAlreadyExistsHTTPException, PlanNotFoundHTTPException, RouterNotFoundHTTPException, UnauthorizedActionHTTPException]
    ),
)
async def update_plan(
    plan_id: int = Path(description="The ID of the plan to update."),
    body: UpdatePlanBody = Body(description="The plan update request."),
    update_plan_use_case: UpdatePlanUseCase = Depends(update_plan_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> PlanResponse:
    command = UpdatePlanCommand(
        authenticated_user_id=authenticated_user.id,
        plan_id=plan_id,
        name=body.name,
        policies=[PlanPolicy.model_validate(policy.model_dump()) for policy in body.policies],
    )
    result = await update_plan_use_case.execute(command)

    match result:
        case UpdatePlanUseCaseSuccess(plan=plan):
            return PlanResponse.model_validate(plan, from_attributes=True)
        case PlanNotFoundError(id=not_found_plan_id):
            raise PlanNotFoundHTTPException(not_found_plan_id)
        case PlanAlreadyExistsError(name=name):
            raise PlanAlreadyExistsHTTPException(name)
        case RouterNotFoundError(id=router_id):
            raise RouterNotFoundHTTPException(router_id=router_id)
        case UserCannotUpdatePlanError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)


@router.delete(
    path=EndpointRoute.ADMIN_PLANS + "/{plan_id}",
    dependencies=[Security(dependency=AccessController())],
    status_code=200,
    responses=get_documentation_responses([PlanNotFoundHTTPException, PlanHasUsersHTTPException, UnauthorizedActionHTTPException]),
)
async def delete_plan(
    plan_id: int = Path(description="The ID of the plan to delete."),
    delete_plan_use_case: DeletePlanUseCase = Depends(delete_plan_use_case_factory),
    authenticated_user: AuthenticatedUserView = Depends(get_authenticated_user),
) -> PlanResponse:
    command = DeletePlanCommand(authenticated_user_id=authenticated_user.id, plan_id=plan_id)
    result = await delete_plan_use_case.execute(command)

    match result:
        case DeletePlanUseCaseSuccess(plan=plan):
            return PlanResponse.model_validate(plan, from_attributes=True)
        case PlanHasUsersError(id=plan_id):
            raise PlanHasUsersHTTPException(plan_id=plan_id)
        case PlanNotFoundError(id=plan_id):
            raise PlanNotFoundHTTPException(plan_id)
        case UserCannotDeletePlanError(user_id=user_id):
            raise UnauthorizedActionHTTPException(user_id)
