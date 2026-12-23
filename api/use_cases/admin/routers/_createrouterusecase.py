from dataclasses import dataclass

from api.domain.router import RouterAuthorization, RouterRepository
from api.domain.router.entities import QosMaxWait, Router, RouterType
from api.domain.router.errors import RouterAliasAlreadyExistsError, RouterNameAlreadyExistsError, UserCannotCreateRouterError


@dataclass
class CreateRouterCommand:
    user_id: int
    name: str
    router_type: RouterType
    aliases: list[str]
    cost_prompt_tokens: float
    cost_completion_tokens: float
    qos_max_wait_seconds: QosMaxWait = QosMaxWait(None)


@dataclass
class CreateRouterUseCaseSuccess:
    router: Router


type CreateRouterUseCaseResult = (
    CreateRouterUseCaseSuccess | RouterNameAlreadyExistsError | RouterAliasAlreadyExistsError | UserCannotCreateRouterError
)


class CreateRouterUseCase:
    def __init__(self, router_repository: RouterRepository, router_authorization: RouterAuthorization):
        self.router_repository = router_repository
        self.router_authorization = router_authorization

    async def execute(self, command: CreateRouterCommand) -> CreateRouterUseCaseResult:
        is_authorized = await self.router_authorization.can_create_router(user_id=command.user_id)

        if not is_authorized:
            return UserCannotCreateRouterError(user_id=command.user_id)

        result = await self.router_repository.create_router(
            name=command.name,
            router_type=command.router_type,
            qos_max_wait_seconds=command.qos_max_wait_seconds,
            cost_prompt_tokens=command.cost_prompt_tokens,
            cost_completion_tokens=command.cost_completion_tokens,
            user_id=command.user_id,
            aliases=command.aliases,
        )

        match result:
            case Router() as router:
                return CreateRouterUseCaseSuccess(router)
            case error:
                return error
