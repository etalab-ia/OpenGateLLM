from unittest.mock import create_autospec

import pytest

from api.domain.model import ModelEnvironmentalImpactsComputer, ModelTokenizer
from api.domain.model.errors import TextNotTokenizableError
from api.domain.plan.entities import PlanPolicy
from api.domain.provider.entities import ProviderType
from api.domain.router import RouterRateLimiter
from api.domain.router.entities import RouterType
from api.domain.usage import UsageContext, UsageRepository
from api.domain.usage.entities import EnvironmentalImpacts, PromptTokensDetails, Usage
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, ProviderFactory, RouterFactory
from api.use_cases.services import UsageBiller

LATENCY = 12000


@pytest.fixture
def mock_model_tokenizer():
    tokenizer = create_autospec(ModelTokenizer, instance=True, spec_set=True)
    tokenizer.compute_tokens.side_effect = lambda texts: len(texts)
    return tokenizer


@pytest.fixture
def mock_model_environmental_impacts_computer():
    computer = create_autospec(ModelEnvironmentalImpactsComputer, instance=True, spec_set=True)
    computer.compute.return_value = EnvironmentalImpacts(kgCO2eq=1.0, kWh=2.0)
    return computer


@pytest.fixture
def mock_router_rate_limiter():
    return create_autospec(RouterRateLimiter, instance=True, spec_set=True)


@pytest.fixture
def mock_usage_context():
    return create_autospec(UsageContext, instance=True, spec_set=True)


@pytest.fixture
def mock_usage_repository():
    return create_autospec(UsageRepository, instance=True, spec_set=True)


@pytest.fixture
def usage_biller(
    mock_model_environmental_impacts_computer, mock_model_tokenizer, mock_router_rate_limiter, mock_usage_context, mock_usage_repository
) -> UsageBiller:
    return UsageBiller(
        model_environmental_impacts_computer=mock_model_environmental_impacts_computer,
        model_tokenizer=mock_model_tokenizer,
        router_rate_limiter=mock_router_rate_limiter,
        usage_context=mock_usage_context,
        usage_repository=mock_usage_repository,
    )


@pytest.fixture
def provider():
    return ProviderFactory(id=1, router_id=1, type=ProviderType.VLLM, model_name="vllm-model", qos_limit=10)


@pytest.fixture
def router(provider):
    return RouterFactory(
        id=1,
        name="test-router",
        type=RouterType.TEXT_GENERATION,
        providers=[provider],
        cost_prompt_tokens=2.0,
        cost_completion_tokens=4.0,
    )


@pytest.fixture
def user():
    return AuthenticatedUserFactory(id=1, without_permission=True, policies=[PlanPolicy(router_id=1, rpm=100), PlanPolicy(router_id=999, tpm=50)])


@pytest.fixture
def admin_user():
    return AuthenticatedUserFactory(id=1, admin=True)


class TestBill:
    def test_should_record_save_and_charge_the_usage_counted_by_the_gateway_when_the_provider_reports_none(
        self, usage_biller, user, router, provider, mock_model_tokenizer, mock_model_environmental_impacts_computer, mock_usage_context, mock_usage_repository, mock_router_rate_limiter
    ):  # fmt: off
        # Arrange
        expected_usage = Usage(
            prompt_tokens=1, completion_tokens=1, total_tokens=2, cost=0.000006, impacts=EnvironmentalImpacts(kgCO2eq=1.0, kWh=2.0)
        )

        # Act
        usage = usage_biller.bill(
            authenticated_user=user,
            router=router,
            provider=provider,
            estimated_prompt_tokens=1,
            completions=["world"],
            provider_usage=None,
            latency=LATENCY,
            ttft=300,
        )

        # Assert
        assert usage == expected_usage
        mock_model_tokenizer.compute_tokens.assert_called_once_with(texts=["world"])
        mock_model_environmental_impacts_computer.compute.assert_called_once_with(
            model_active_params=provider.model_active_params,
            model_total_params=provider.model_total_params,
            model_zone=provider.model_hosting_zone,
            completion_tokens=1,
            request_latency=LATENCY,
        )
        mock_usage_context.record_usage.assert_called_once_with(usage=expected_usage, latency=LATENCY, ttft=300)
        mock_usage_repository.save_record.assert_called_once_with(record=mock_usage_context.get_record.return_value)
        mock_router_rate_limiter.update_rate_limit_state.assert_called_once_with(
            user_id=user.id,
            router_policy=PlanPolicy(router_id=router.id, rpm=100),
            prompt_tokens=1,
            completion_tokens=1,
            cached_tokens=0,
        )

    def test_should_bill_the_provider_token_counts_when_the_provider_reports_its_usage(
        self, usage_biller, user, router, provider, mock_model_tokenizer, mock_router_rate_limiter
    ):
        # Arrange
        provider_usage = Usage(prompt_tokens=67, completion_tokens=38, total_tokens=105, prompt_tokens_details=PromptTokensDetails(cached_tokens=25))

        # Act
        usage = usage_biller.bill(
            authenticated_user=user,
            router=router,
            provider=provider,
            estimated_prompt_tokens=1,
            completions=["world"],
            provider_usage=provider_usage,
            latency=LATENCY,
        )

        # Assert
        assert usage == Usage(
            prompt_tokens=67,
            completion_tokens=38,
            total_tokens=105,
            cost=0.000286,
            impacts=EnvironmentalImpacts(kgCO2eq=1.0, kWh=2.0),
            prompt_tokens_details=PromptTokensDetails(cached_tokens=25),
        )
        mock_model_tokenizer.compute_tokens.assert_not_called()
        mock_router_rate_limiter.update_rate_limit_state.assert_called_once_with(
            user_id=user.id,
            router_policy=PlanPolicy(router_id=router.id, rpm=100),
            prompt_tokens=67,
            completion_tokens=38,
            cached_tokens=25,
        )

    def test_should_bill_the_estimated_prompt_tokens_when_the_provider_reports_zero(
        self, usage_biller, user, router, provider, mock_router_rate_limiter
    ):
        # Act
        usage = usage_biller.bill(
            authenticated_user=user,
            router=router,
            provider=provider,
            estimated_prompt_tokens=67,
            completions=["world"],
            provider_usage=Usage(prompt_tokens=0, completion_tokens=38, total_tokens=38),
            latency=LATENCY,
        )

        # Assert
        assert (usage.prompt_tokens, usage.completion_tokens, usage.total_tokens) == (67, 38, 105)
        assert mock_router_rate_limiter.update_rate_limit_state.call_args.kwargs["prompt_tokens"] == 67

    def test_should_bill_no_completion_tokens_and_record_the_error_when_the_completion_cannot_be_tokenized(
        self, usage_biller, user, router, provider, mock_model_tokenizer, mock_usage_context, mock_usage_repository, mock_router_rate_limiter
    ):
        # Arrange
        mock_model_tokenizer.compute_tokens.side_effect = None
        mock_model_tokenizer.compute_tokens.return_value = TextNotTokenizableError()

        # Act
        usage = usage_biller.bill(
            authenticated_user=user,
            router=router,
            provider=provider,
            estimated_prompt_tokens=1,
            completions=["world"],
            provider_usage=None,
            latency=LATENCY,
        )

        # Assert
        assert usage.prompt_tokens == 1
        assert usage.completion_tokens == 0
        mock_usage_context.record_error.assert_called_once_with(error="TextNotTokenizableError")
        mock_usage_repository.save_record.assert_called_once_with(record=mock_usage_context.get_record.return_value)
        mock_router_rate_limiter.update_rate_limit_state.assert_called_once_with(
            user_id=user.id,
            router_policy=PlanPolicy(router_id=router.id, rpm=100),
            prompt_tokens=1,
            completion_tokens=0,
            cached_tokens=0,
        )

    def test_should_save_the_usage_without_charging_the_rate_limits_when_the_user_is_an_administrator(
        self, usage_biller, admin_user, router, provider, mock_usage_context, mock_usage_repository, mock_router_rate_limiter
    ):
        # Act
        usage_biller.bill(
            authenticated_user=admin_user,
            router=router,
            provider=provider,
            estimated_prompt_tokens=1,
            completions=["world"],
            provider_usage=None,
            latency=LATENCY,
        )

        # Assert
        mock_usage_repository.save_record.assert_called_once_with(record=mock_usage_context.get_record.return_value)
        mock_router_rate_limiter.update_rate_limit_state.assert_not_called()
