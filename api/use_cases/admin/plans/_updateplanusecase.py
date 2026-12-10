from dataclasses import dataclass

from api.domain.plan import PlanAuthorization, PlanRepository
from api.domain.plan.entities import Plan, PlanPolicy
from api.domain.plan.errors import PlanAlreadyExistsError, PlanNotFoundError, UserCannotUpdatePlanError
from api.domain.router.errors import RouterNotFoundError


@dataclass
class UpdatePlanCommand:
    authenticated_user_id: int
    plan_id: int
    name: str
    policies: list[PlanPolicy]


@dataclass
class UpdatePlanUseCaseSuccess:
    plan: Plan


type UpdatePlanUseCaseResult = UpdatePlanUseCaseSuccess | PlanNotFoundError | PlanAlreadyExistsError | RouterNotFoundError | UserCannotUpdatePlanError


class UpdatePlanUseCase:
    def __init__(self, plan_repository: PlanRepository, plan_authorization: PlanAuthorization):
        self.plan_repository = plan_repository
        self.plan_authorization = plan_authorization

    async def execute(self, command: UpdatePlanCommand) -> UpdatePlanUseCaseResult:
        is_authorized = await self.plan_authorization.can_update_plan(user_id=command.authenticated_user_id, plan_id=command.plan_id)
        if not is_authorized:
            return UserCannotUpdatePlanError(user_id=command.authenticated_user_id)

        match await self.plan_repository.get_plan_by_id(plan_id=command.plan_id):
            case Plan() as plan:
                pass
            case PlanNotFoundError() as error:
                return error

        match await self.plan_repository.update_plan(plan=plan.with_name(command.name).with_policies(command.policies)):
            case Plan() as updated_plan:
                return UpdatePlanUseCaseSuccess(plan=updated_plan)
            case PlanAlreadyExistsError() | PlanNotFoundError() | RouterNotFoundError() as error:
                return error
