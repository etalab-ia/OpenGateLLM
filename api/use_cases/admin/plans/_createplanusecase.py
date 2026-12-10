from dataclasses import dataclass

from api.domain.plan import PlanAuthorization, PlanRepository
from api.domain.plan.entities import Plan, PlanPolicy
from api.domain.plan.errors import PlanAlreadyExistsError, UserCannotCreatePlanError
from api.domain.router.errors import RouterNotFoundError


@dataclass
class CreatePlanCommand:
    authenticated_user_id: int
    name: str
    policies: list[PlanPolicy]


@dataclass
class CreatePlanUseCaseSuccess:
    plan: Plan


type CreatePlanUseCaseResult = CreatePlanUseCaseSuccess | PlanAlreadyExistsError | RouterNotFoundError | UserCannotCreatePlanError


class CreatePlanUseCase:
    def __init__(self, plan_repository: PlanRepository, plan_authorization: PlanAuthorization):
        self.plan_repository = plan_repository
        self.plan_authorization = plan_authorization

    async def execute(self, command: CreatePlanCommand) -> CreatePlanUseCaseResult:
        is_authorized = await self.plan_authorization.can_create_plan(user_id=command.authenticated_user_id)
        if not is_authorized:
            return UserCannotCreatePlanError(user_id=command.authenticated_user_id)

        match await self.plan_repository.create_plan(name=command.name, policies=command.policies):
            case Plan() as plan:
                return CreatePlanUseCaseSuccess(plan=plan)
            case PlanAlreadyExistsError() | RouterNotFoundError() as error:
                return error
