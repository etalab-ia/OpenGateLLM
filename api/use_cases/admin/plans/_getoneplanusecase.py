from dataclasses import dataclass

from api.domain.plan import PlanAuthorization, PlanRepository
from api.domain.plan.entities import Plan
from api.domain.plan.errors import PlanNotFoundError, UserCannotReadPlanError


@dataclass
class GetOnePlanCommand:
    authenticated_user_id: int
    plan_id: int


@dataclass
class GetOnePlanUseCaseSuccess:
    plan: Plan


type GetOnePlanUseCaseResult = GetOnePlanUseCaseSuccess | PlanNotFoundError | UserCannotReadPlanError


class GetOnePlanUseCase:
    def __init__(self, plan_repository: PlanRepository, plan_authorization: PlanAuthorization):
        self.plan_repository = plan_repository
        self.plan_authorization = plan_authorization

    async def execute(self, command: GetOnePlanCommand) -> GetOnePlanUseCaseResult:
        is_authorized = await self.plan_authorization.can_read_plan(user_id=command.authenticated_user_id, plan_id=command.plan_id)
        if not is_authorized:
            return UserCannotReadPlanError(user_id=command.authenticated_user_id)

        result = await self.plan_repository.get_plan_by_id(plan_id=command.plan_id)
        match result:
            case Plan() as plan:
                return GetOnePlanUseCaseSuccess(plan=plan)
            case PlanNotFoundError():
                return PlanNotFoundError(id=command.plan_id)
