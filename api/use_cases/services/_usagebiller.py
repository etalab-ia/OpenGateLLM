from api.domain.model import ModelEnvironmentalImpactsComputer, ModelTokenizer
from api.domain.model.errors import TextNotTokenizableError
from api.domain.provider.entities import Provider
from api.domain.router import RouterRateLimiter
from api.domain.router.entities import Router
from api.domain.usage import UsageContext, UsageRepository
from api.domain.usage.entities import BilledTokens, PromptTokensDetails, Usage
from api.domain.user.views import AuthenticatedUserView


class UsageBiller:
    def __init__(
        self,
        model_environmental_impacts_computer: ModelEnvironmentalImpactsComputer,
        model_tokenizer: ModelTokenizer,
        router_rate_limiter: RouterRateLimiter,
        usage_context: UsageContext,
        usage_repository: UsageRepository,
    ) -> None:
        self.model_environmental_impacts_computer = model_environmental_impacts_computer
        self.model_tokenizer = model_tokenizer
        self.router_rate_limiter = router_rate_limiter
        self.usage_context = usage_context
        self.usage_repository = usage_repository

    def bill(
        self,
        authenticated_user: AuthenticatedUserView,
        router: Router,
        provider: Provider,
        estimated_prompt_tokens: int,
        completions: list[str],
        provider_usage: Usage | None,
        latency: int,
        ttft: int | None = None,
    ) -> Usage:
        """Compute the usage of a served request, record it on the trace, save it and charge it on the rate limits."""
        billed_tokens = self._get_billed_tokens(
            estimated_prompt_tokens=estimated_prompt_tokens, completions=completions, provider_usage=provider_usage
        )
        usage = self._compute_usage(provider=provider, router=router, billed_tokens=billed_tokens, latency=latency)
        self._record_and_save_usage(usage=usage, latency=latency, ttft=ttft)
        self._charge_rate_limits(authenticated_user=authenticated_user, router=router, usage=usage)

        return usage

    def _get_billed_tokens(self, estimated_prompt_tokens: int, completions: list[str], provider_usage: Usage | None) -> BilledTokens:
        if provider_usage is None:
            return BilledTokens(prompt_tokens=estimated_prompt_tokens, completion_tokens=self._count_completion_tokens(completions=completions))

        return BilledTokens(
            prompt_tokens=provider_usage.prompt_tokens or estimated_prompt_tokens,
            completion_tokens=provider_usage.completion_tokens,
            cached_tokens=provider_usage.prompt_tokens_details.cached_tokens,
        )

    def _count_completion_tokens(self, completions: list[str]) -> int:
        result = self.model_tokenizer.compute_tokens(texts=completions)
        match result:
            case int() as completion_tokens:
                return completion_tokens
            case TextNotTokenizableError() as error:
                # the provider already answered: the client gets its completion, unbilled, and the trace shows why
                self.usage_context.record_error(error=type(error).__name__)
                return 0

    def _compute_usage(self, provider: Provider, router: Router, billed_tokens: BilledTokens, latency: int) -> Usage:
        environmental_impacts = self.model_environmental_impacts_computer.compute(
            model_active_params=provider.model_active_params,
            model_total_params=provider.model_total_params,
            model_zone=provider.model_hosting_zone,
            completion_tokens=billed_tokens.completion_tokens,
            request_latency=latency,
        )
        cost = Usage.compute_request_cost(
            prompt_tokens=billed_tokens.prompt_tokens,
            completion_tokens=billed_tokens.completion_tokens,
            cost_prompt_tokens=router.cost_prompt_tokens,
            cost_completion_tokens=router.cost_completion_tokens,
        )

        return Usage(
            prompt_tokens=billed_tokens.prompt_tokens,
            completion_tokens=billed_tokens.completion_tokens,
            total_tokens=billed_tokens.prompt_tokens + billed_tokens.completion_tokens,
            cost=cost,
            impacts=environmental_impacts,
            prompt_tokens_details=PromptTokensDetails(cached_tokens=billed_tokens.cached_tokens),
        )

    def _record_and_save_usage(self, usage: Usage, latency: int, ttft: int | None) -> None:
        self.usage_context.record_usage(usage=usage, latency=latency, ttft=ttft)
        self.usage_repository.save_record(record=self.usage_context.get_record())

    def _charge_rate_limits(self, authenticated_user: AuthenticatedUserView, router: Router, usage: Usage) -> None:
        if authenticated_user.is_admin:
            return

        self.router_rate_limiter.update_rate_limit_state(
            user_id=authenticated_user.id,
            router_policy=authenticated_user.policy_for(router_id=router.id),
            prompt_tokens=usage.prompt_tokens,
            completion_tokens=usage.completion_tokens,
            cached_tokens=usage.prompt_tokens_details.cached_tokens,
        )
