from dataclasses import dataclass

from api.domain.model import ModelTokenizer
from api.domain.model.errors import TextNotTokenizableError
from api.domain.router import RouterRateLimiter, RouterRepository
from api.domain.router.entities import Router, RouterRateLimitState, RouterType
from api.domain.router.errors import RouterHasNoProvidersError, RouterHasWrongTypeError, RouterNotFoundError, RouterRateLimitExceededError
from api.domain.usage import UsageContext
from api.domain.user.errors import UserHasNoAccessToRouterError
from api.domain.user.views import AuthenticatedUserView

from ._forwardingcommand import ForwardingCommand


@dataclass
class AdmittedRequest:
    router: Router
    estimated_prompt_tokens: int
    remaining_rate_limits: RouterRateLimitState

    def build_limit_headers(self, charged: bool = True) -> dict[str, str]:
        return self.remaining_rate_limits.build_limit_headers(self.estimated_prompt_tokens, charged=charged)


type RequestAdmissionError = (
    RouterNotFoundError
    | RouterHasNoProvidersError
    | RouterHasWrongTypeError
    | UserHasNoAccessToRouterError
    | TextNotTokenizableError
    | RouterRateLimitExceededError
)


class RequestAdmitter:
    def __init__(
        self,
        model_tokenizer: ModelTokenizer,
        router_rate_limiter: RouterRateLimiter,
        router_repository: RouterRepository,
        usage_context: UsageContext,
    ) -> None:
        self.model_tokenizer = model_tokenizer
        self.router_rate_limiter = router_rate_limiter
        self.router_repository = router_repository
        self.usage_context = usage_context

    async def admit(self, command: ForwardingCommand, router_type: RouterType) -> AdmittedRequest | RequestAdmissionError:
        authenticated_user = command.authenticated_user

        result = await self.router_repository.get_router_by_name_or_alias(name_or_alias=command.model)
        match result:
            case Router() as router:
                pass
            case error:
                return error

        self.usage_context.record_router(router_id=router.id, router_name=router.name)

        if (error := self._check_router_is_usable(authenticated_user=authenticated_user, router=router, router_type=router_type)) is not None:
            return error

        result = self.model_tokenizer.compute_tokens(texts=command.get_prompts())
        match result:
            case int() as estimated_prompt_tokens:
                pass
            case error:
                return error

        result = await self._get_remaining_rate_limits(
            authenticated_user=authenticated_user, router=router, estimated_prompt_tokens=estimated_prompt_tokens
        )
        match result:
            case RouterRateLimitState() as remaining_rate_limits:
                pass
            case error:
                return error

        return AdmittedRequest(router=router, estimated_prompt_tokens=estimated_prompt_tokens, remaining_rate_limits=remaining_rate_limits)

    def _check_router_is_usable(
        self,
        authenticated_user: AuthenticatedUserView,
        router: Router,
        router_type: RouterType,
    ) -> RouterHasNoProvidersError | RouterHasWrongTypeError | UserHasNoAccessToRouterError | None:
        if not router.has_providers:
            return RouterHasNoProvidersError(id=router.id)
        if router.type != router_type:
            return RouterHasWrongTypeError(id=router.id, actual_type=router.type, expected_type=router_type)
        if not authenticated_user.can_access_router(router_id=router.id):
            return UserHasNoAccessToRouterError(id=router.id)

        return None

    async def _get_remaining_rate_limits(
        self,
        authenticated_user: AuthenticatedUserView,
        router: Router,
        estimated_prompt_tokens: int,
    ) -> RouterRateLimitState | RouterRateLimitExceededError:
        if authenticated_user.is_admin:
            return RouterRateLimitState.unlimited()

        remaining_rate_limits = await self.router_rate_limiter.get_rate_limit_state(
            user_id=authenticated_user.id,
            router_policy=authenticated_user.policy_for(router_id=router.id),
        )
        exceeded_limit_types = remaining_rate_limits.exceeded_limits(prompt_tokens=estimated_prompt_tokens)
        if exceeded_limit_types:
            return RouterRateLimitExceededError(
                id=router.id,
                limit_type=exceeded_limit_types[0],
                headers=remaining_rate_limits.build_limit_headers(estimated_prompt_tokens, charged=False),
            )

        return remaining_rate_limits
