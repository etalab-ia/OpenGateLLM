from fastapi import Depends, Path, Security

from api.dependencies import get_one_plan_use_case_factory
from api.domain.plan.errors import PlanNotFoundError, UserCannotReadPlanError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.fastapi.accesscontroller import AccessController
from api.infrastructure.fastapi.dependencies import get_authenticated_user
from api.infrastructure.fastapi.documentation import get_documentation_responses
from api.infrastructure.fastapi.endpoints.admin import router
from api.infrastructure.fastapi.endpoints.exceptions import PlanNotFoundHTTPException, UnauthorizedActionHTTPException
from api.infrastructure.fastapi.routes import EndpointRoute
from api.infrastructure.fastapi.schemas.admin.plans import PlanResponse
from api.use_cases.admin.plans import GetOnePlanCommand, GetOnePlanUseCase, GetOnePlanUseCaseSuccess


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
