from dataclasses import dataclass

from api.domain.plan import PlanAuthorization, PlanRepository
from api.domain.plan.entities import Plan
from api.domain.plan.errors import PlanHasUsersError, PlanNotFoundError, UserCannotDeletePlanError


@dataclass
class DeletePlanCommand:
    authenticated_user_id: int
    plan_id: int


@dataclass
class DeletePlanUseCaseSuccess:
    plan: Plan


type DeletePlanUseCaseResult = DeletePlanUseCaseSuccess | PlanHasUsersError | PlanNotFoundError | UserCannotDeletePlanError


class DeletePlanUseCase:
    def __init__(self, plan_repository: PlanRepository, plan_authorization: PlanAuthorization):
        self.plan_repository = plan_repository
        self.plan_authorization = plan_authorization

    async def execute(self, command: DeletePlanCommand) -> DeletePlanUseCaseResult:
        is_authorized = await self.plan_authorization.can_delete_plan(user_id=command.authenticated_user_id, plan_id=command.plan_id)
        if not is_authorized:
            return UserCannotDeletePlanError(user_id=command.authenticated_user_id)

        result = await self.plan_repository.delete_plan(plan_id=command.plan_id)
        match result:
            case Plan() as plan:
                return DeletePlanUseCaseSuccess(plan=plan)
            case PlanHasUsersError() as error:
                return error
            case PlanNotFoundError():
                return PlanNotFoundError(id=command.plan_id)
