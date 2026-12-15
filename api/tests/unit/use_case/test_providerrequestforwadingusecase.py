import asyncio
from dataclasses import dataclass
import random
from unittest.mock import ANY, AsyncMock, Mock, call, create_autospec
from uuid import uuid4

import pytest

from api.domain import ForwardablePayload
from api.domain.model import ModelEnvironmentalImpactsComputer, ModelTokenizer
from api.domain.model.errors import TextNotTokenizableError, TooBusyModelError
from api.domain.provider import ProviderClient
from api.domain.provider.entities import ProviderEndpoint, ProviderJsonResponse, ProviderLoads, ProviderResponse, Providers, ProviderType, QosLimit
from api.domain.provider.errors import NoAvailableProviderError, ProviderAdapterValidationRequestError
from api.domain.role.entities import Limit, LimitType
from api.domain.router import (
    ProviderLimitsCannotBeEnforced,
    ProviderReservation,
    ProviderReservationRefused,
    RouterConcurrencyLimiter,
    RouterRateLimiter,
    RouterRepository,
    RouterWaitingQueue,
)
from api.domain.router.entities import RouterRateLimitState, RouterType, RpmRateLimitState, TpmRateLimitState
from api.domain.router.errors import RouterHasNoProvidersError, RouterHasWrongTypeError, RouterNotFoundError, RouterRateLimitExceededError
from api.domain.usage import UsageContext, UsageRepository
from api.domain.usage.entities import EnvironmentalImpacts, PromptTokensDetails, Usage
from api.domain.user.errors import UserHasNoAccessToRouterError
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory, ProviderFactory, RouterFactory
from api.use_cases._providerrequestforwardingusecase import (
    ForwardingCommand,
    ProviderRequestForwardingUseCase,
    ProviderRequestForwardingUseCaseResult,
    ProviderRequestForwardingUseCaseSuccess,
)

REQUEST_ID = uuid4().hex


class ForwardingTestPayload(ForwardablePayload):
    model: str | None = "test-router"

    def get_prompts(self) -> list[str]:
        return ["hello"]


class ForwardingTestData(ProviderJsonResponse):
    id: str = "req-1"
    usage: Usage | None = None

    def get_completions(self) -> list[str]:
        return ["world"]


class ForwardingTestCommand(ForwardingCommand[ForwardingTestPayload]): ...


@dataclass
class ForwardingTestPreconditionError:
    """Stands for the error a subclass returns from `_check_command` — `AudioFileSizeLimitExceededError` is the real one."""


class ForwardingTestUseCase(ProviderRequestForwardingUseCase[ForwardingTestCommand, ProviderRequestForwardingUseCaseResult[ForwardingTestData]]):
    ROUTER_TYPE = RouterType.TEXT_GENERATION
    ENDPOINT = ProviderEndpoint.CHAT_COMPLETIONS


@pytest.fixture
def model_tokenizer():
    tokenizer = create_autospec(ModelTokenizer, instance=True, spec_set=True)
    tokenizer.compute_tokens.side_effect = lambda texts: len(texts)
    return tokenizer


@pytest.fixture
def model_environmental_impacts_computer():
    computer = create_autospec(ModelEnvironmentalImpactsComputer, instance=True, spec_set=True)
    computer.compute.return_value = EnvironmentalImpacts(kgCO2eq=1.0, kWh=2.0)
    return computer


@pytest.fixture
def provider_client():
    return create_autospec(ProviderClient, instance=True, spec_set=True)


@pytest.fixture
def router_concurrency_limiter():
    return create_autospec(RouterConcurrencyLimiter, instance=True, spec_set=True)


@pytest.fixture
def router_waiting_queue():
    return create_autospec(RouterWaitingQueue, instance=True, spec_set=True)


@pytest.fixture
def router_rate_limiter():
    return create_autospec(RouterRateLimiter, instance=True, spec_set=True)


@pytest.fixture
def router_repository():
    return create_autospec(RouterRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_usage_context():
    usage_context = create_autospec(UsageContext, instance=True, spec_set=True)
    usage_context.get_request_id.return_value = REQUEST_ID
    return usage_context


@pytest.fixture
def mock_usage_repository():
    return create_autospec(UsageRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_random_generator():
    random_generator = create_autospec(random.Random, instance=True, spec_set=True)
    random_generator.sample.side_effect = lambda population, k: list(population)[:k]
    random_generator.random.return_value = 0.5
    random_generator.choice.side_effect = lambda candidates: candidates[0]
    random_generator.randint.side_effect = lambda low, high: low
    return random_generator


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
def provider():
    return ProviderFactory(id=1, router_id=1, type=ProviderType.VLLM, model_name="vllm-model", qos_limit=10)


@pytest.fixture
def sample_data():
    return ForwardingTestData()


@pytest.fixture
def payload():
    return ForwardingTestPayload()


@pytest.fixture
def admin_user():
    return AuthenticatedUserFactory(id=1, admin=True)


@pytest.fixture
def user_with_router_access():
    return AuthenticatedUserFactory(
        id=1,
        without_permission=True,
        limits=[
            Limit(router_id=1, type=LimitType.RPM, value=100),
            Limit(router_id=999, type=LimitType.TPM, value=50),
        ],
    )


@pytest.fixture
def use_case(
    model_environmental_impacts_computer,
    model_tokenizer,
    provider_client,
    router_concurrency_limiter,
    router_waiting_queue,
    router_rate_limiter,
    router_repository,
    mock_usage_context,
    mock_usage_repository,
    mock_random_generator,
) -> ForwardingTestUseCase:
    return ForwardingTestUseCase(
        model_environmental_impacts_computer=model_environmental_impacts_computer,
        model_tokenizer=model_tokenizer,
        provider_client=provider_client,
        router_concurrency_limiter=router_concurrency_limiter,
        router_waiting_queue=router_waiting_queue,
        router_rate_limiter=router_rate_limiter,
        router_repository=router_repository,
        usage_context=mock_usage_context,
        usage_repository=mock_usage_repository,
        random_generator=mock_random_generator,
    )


class TestGetUsableRouter:
    @pytest.mark.asyncio
    async def test_should_return_repository_error_when_router_does_not_exist(self, use_case, admin_user):
        # Arrange
        use_case.router_repository.get_router_by_name_or_alias.return_value = RouterNotFoundError(name="test-router")

        # Act
        result = await use_case._get_usable_router(authenticated_user=admin_user, model_name_or_alias="test-router")

        # Assert
        assert isinstance(result, RouterNotFoundError)
        use_case.router_repository.get_router_by_name_or_alias.assert_awaited_once_with(name_or_alias="test-router")
        use_case.usage_context.record_router.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_router_has_no_providers_error_when_router_has_no_providers(self, use_case, admin_user):
        # Arrange
        router = RouterFactory(id=1, name="test-router", type=RouterType.TEXT_GENERATION, providers=[])
        use_case.router_repository.get_router_by_name_or_alias.return_value = router

        # Act
        result = await use_case._get_usable_router(authenticated_user=admin_user, model_name_or_alias="test-router")

        # Assert
        assert isinstance(result, RouterHasNoProvidersError)
        assert result.id == 1
        use_case.usage_context.record_router.assert_called_once_with(router_id=router.id, router_name=router.name)

    @pytest.mark.asyncio
    async def test_should_return_router_has_wrong_type_error_when_router_type_does_not_match(self, use_case, admin_user):
        # Arrange
        router = RouterFactory(id=1, name="test-router", type=RouterType.TEXT_EMBEDDINGS_INFERENCE, providers=[ProviderFactory()])
        use_case.router_repository.get_router_by_name_or_alias.return_value = router

        # Act
        result = await use_case._get_usable_router(authenticated_user=admin_user, model_name_or_alias="test-router")

        # Assert
        assert isinstance(result, RouterHasWrongTypeError)
        assert result.actual_type == RouterType.TEXT_EMBEDDINGS_INFERENCE
        assert result.expected_type == RouterType.TEXT_GENERATION

    @pytest.mark.asyncio
    async def test_should_return_user_has_no_access_error_when_user_cannot_access_router(self, use_case, router):
        # Arrange
        user = AuthenticatedUserFactory(id=1, without_permission=True, limits=[])
        use_case.router_repository.get_router_by_name_or_alias.return_value = router

        # Act
        result = await use_case._get_usable_router(authenticated_user=user, model_name_or_alias="test-router")

        # Assert
        assert isinstance(result, UserHasNoAccessToRouterError)
        assert result.id == router.id

    @pytest.mark.asyncio
    async def test_should_return_router_when_checks_pass(self, use_case, admin_user, router):
        # Arrange
        use_case.router_repository.get_router_by_name_or_alias.return_value = router

        # Act
        result = await use_case._get_usable_router(authenticated_user=admin_user, model_name_or_alias="test-router")

        # Assert
        assert result is router
        use_case.usage_context.record_router.assert_called_once_with(router_id=router.id, router_name=router.name)


class TestGetRemainingRateLimits:
    @pytest.mark.asyncio
    async def test_should_return_an_unlimited_state_without_calling_limiter_when_user_is_admin(self, use_case, admin_user, router):
        # Act
        result = await use_case._get_remaining_rate_limits(authenticated_user=admin_user, router=router, estimated_prompt_tokens=1)

        # Assert
        assert result == RouterRateLimitState.unlimited()
        use_case.router_rate_limiter.get_rate_limit_state.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_rate_limit_exceeded_error_when_a_limit_is_exceeded(self, use_case, user_with_router_access, router):
        # Arrange
        rate_limit_state = RouterRateLimitState.unlimited()
        rate_limit_state.rpm = RpmRateLimitState(value=10, remaining=0, reset=0)
        use_case.router_rate_limiter.get_rate_limit_state.return_value = rate_limit_state

        # Act
        result = await use_case._get_remaining_rate_limits(authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1)

        # Assert
        assert isinstance(result, RouterRateLimitExceededError)
        assert result.id == router.id
        assert result.limit_type == LimitType.RPM
        assert result.headers == rate_limit_state.build_limit_headers(1)
        use_case.router_rate_limiter.get_rate_limit_state.assert_awaited_once_with(
            user_id=user_with_router_access.id,
            router_limits=[Limit(router_id=1, type=LimitType.RPM, value=100)],
            router_id=router.id,
        )

    @pytest.mark.asyncio
    async def test_should_return_rate_limit_exceeded_error_without_updating_state_when_prompt_exceeds_remaining_tokens(
        self, use_case, user_with_router_access, router
    ):
        # Arrange
        rate_limit_state = RouterRateLimitState.unlimited()
        rate_limit_state.tpm = TpmRateLimitState(value=100, remaining=9, reset=0)
        use_case.router_rate_limiter.get_rate_limit_state.return_value = rate_limit_state

        # Act
        result = await use_case._get_remaining_rate_limits(authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=10)

        # Assert
        assert isinstance(result, RouterRateLimitExceededError)
        assert result.id == router.id
        assert result.limit_type == LimitType.TPM
        assert result.headers["x-ratelimit-remaining-tokens"] == "9"
        use_case.router_rate_limiter.get_rate_limit_state.assert_awaited_once_with(
            user_id=user_with_router_access.id,
            router_limits=[Limit(router_id=1, type=LimitType.RPM, value=100)],
            router_id=router.id,
        )

    @pytest.mark.asyncio
    async def test_should_return_the_remaining_rate_limits_when_non_admin_user_is_within_limits(self, use_case, user_with_router_access, router):
        # Arrange
        rate_limit_state = RouterRateLimitState.unlimited()
        use_case.router_rate_limiter.get_rate_limit_state.return_value = rate_limit_state

        # Act
        result = await use_case._get_remaining_rate_limits(authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1)

        # Assert
        assert result is rate_limit_state
        use_case.router_rate_limiter.get_rate_limit_state.assert_awaited_once_with(
            user_id=user_with_router_access.id,
            router_limits=[Limit(router_id=1, type=LimitType.RPM, value=100)],
            router_id=router.id,
        )


class TestForwardRequestToProvider:
    @pytest.fixture(autouse=True)
    def configure_provider_flow(self, use_case, provider, sample_data):
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={provider.id: 0})
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=provider, request_id=REQUEST_ID)
        use_case.provider_client.forward.return_value = ProviderResponse(data=sample_data)

    @pytest.mark.asyncio
    async def test_should_return_request_validation_error_when_provider_call_rejects_request(
        self, use_case, router, provider, payload, user_with_router_access
    ):
        # Arrange
        validation_error = ProviderAdapterValidationRequestError(provider_type=ProviderType.VLLM, errors=[{"msg": "invalid"}])
        use_case.provider_client.forward.return_value = validation_error

        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert
        assert result == validation_error
        use_case.provider_client.forward.assert_awaited_once()
        forwarded_request = use_case.provider_client.forward.call_args.kwargs["request"]
        assert forwarded_request.endpoint == ForwardingTestUseCase.ENDPOINT
        assert forwarded_request.payload == payload
        assert forwarded_request.id
        use_case.usage_context.record_provider.assert_called_once_with(provider_id=provider.id, provider_model_name=provider.model_name)
        use_case.usage_context.record_usage.assert_not_called()
        use_case.usage_repository.save_record.assert_not_called()
        use_case.router_rate_limiter.update_rate_limit_state.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_forward_error_when_provider_call_fails(self, use_case, router, provider, payload, user_with_router_access):
        # Arrange
        provider_error = TooBusyModelError(status_code=503, detail="busy")
        use_case.provider_client.forward.return_value = provider_error

        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert
        assert result == provider_error
        use_case.usage_context.record_usage.assert_not_called()
        use_case.usage_repository.save_record.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_release_the_reservation_when_the_provider_call_raises(self, use_case, router, provider, payload, user_with_router_access):
        # Arrange
        use_case.provider_client.forward.side_effect = TypeError("adapter blew up while converting the response")

        # Act
        with pytest.raises(TypeError):
            await use_case._forward_request_to_provider(
                authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
            )

        # Assert
        use_case.router_concurrency_limiter.release.assert_awaited_once_with(
            reservation=ProviderReservation(provider=provider, request_id=REQUEST_ID)
        )

    @pytest.mark.asyncio
    async def test_should_return_no_available_provider_after_immediate_rejection(self, use_case, router, payload, user_with_router_access):
        # Arrange
        router.qos_retries_before_reject = 0
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()

        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert
        assert isinstance(result, NoAvailableProviderError)
        assert result.router_id == router.id
        assert 1 <= result.retry_after <= 2
        use_case.provider_client.forward.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_retry_full_admission_with_same_request_id_then_forward(self, use_case, router, provider, payload, user_with_router_access):
        # Arrange
        router.qos_retries_before_reject = 2
        provider_with_limit = provider.with_qos_limit(QosLimit(2))
        router.providers = Providers([provider_with_limit])
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={provider_with_limit.id: 2})
        use_case.router_concurrency_limiter.reserve.side_effect = [
            ProviderReservationRefused(),
            ProviderReservationRefused(),
            ProviderReservation(provider=provider_with_limit, request_id=REQUEST_ID),
        ]

        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert
        assert isinstance(result, ProviderResponse)
        assert use_case.router_concurrency_limiter.reserve.await_count == 3
        request_ids = {
            reservation_attempt.kwargs["request_id"] for reservation_attempt in use_case.router_concurrency_limiter.reserve.await_args_list
        }
        assert len(request_ids) == 1
        assert all(
            reservation_attempt.kwargs["limit"] == QosLimit(2) for reservation_attempt in use_case.router_concurrency_limiter.reserve.await_args_list
        )
        assert use_case.router_waiting_queue.wait_for_capacity.await_args_list == [call(seconds=0.5), call(seconds=0.5)]
        assert use_case.provider_client.forward.await_args.kwargs["request"].id == request_ids.pop()

    @pytest.mark.asyncio
    async def test_should_return_no_available_provider_after_retries_exhausted(self, use_case, router, payload, user_with_router_access):
        # Arrange
        router.qos_retries_before_reject = 4
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()

        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert: 4 retries spaced by 0.5 s, so the client waits between 2 and 4 s
        assert isinstance(result, NoAvailableProviderError)
        assert result.router_id == router.id
        assert 2 <= result.retry_after <= 4
        assert use_case.router_concurrency_limiter.reserve.await_count == 5

    @pytest.mark.asyncio
    async def test_should_enrich_usage_when_formatted_response_has_data(
        self, use_case, router, provider, sample_data, payload, model_tokenizer, model_environmental_impacts_computer, user_with_router_access
    ):
        # Arrange
        use_case.usage_context.elapsed_ms.return_value = 12000

        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert
        assert isinstance(result, ProviderResponse)
        assert result.data.id == sample_data.id
        assert result.data.usage == Usage(
            prompt_tokens=1,
            completion_tokens=1,
            total_tokens=2,
            cost=0.000006,
            impacts=EnvironmentalImpacts(kgCO2eq=1.0, kWh=2.0),
        )
        forwarded_request = use_case.provider_client.forward.call_args.kwargs["request"]
        use_case.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=forwarded_request.id, provider=provider, limit=QosLimit(None), router=ANY
        )
        use_case.router_concurrency_limiter.release.assert_awaited_once_with(
            reservation=ProviderReservation(provider=provider, request_id=REQUEST_ID)
        )
        assert forwarded_request.endpoint == ForwardingTestUseCase.ENDPOINT
        assert forwarded_request.payload == payload
        assert forwarded_request.id == REQUEST_ID

        model_tokenizer.compute_tokens.assert_called_once_with(texts=["world"])
        model_environmental_impacts_computer.compute.assert_called_once_with(
            model_active_params=provider.model_active_params,
            model_total_params=provider.model_total_params,
            model_zone=provider.model_hosting_zone,
            completion_tokens=1,
            request_latency=12000,
        )
        use_case.usage_context.record_usage.assert_called_once_with(
            usage=Usage(
                prompt_tokens=1,
                completion_tokens=1,
                total_tokens=2,
                cost=0.000006,
                impacts=EnvironmentalImpacts(kgCO2eq=1.0, kWh=2.0),
            ),
            latency=12000,
            ttft=None,
        )
        use_case.usage_repository.save_record.assert_called_once_with(record=use_case.usage_context.get_record.return_value)
        use_case.router_rate_limiter.update_rate_limit_state.assert_called_once_with(
            user_id=user_with_router_access.id,
            router_limits=[Limit(router_id=router.id, type=LimitType.RPM, value=100)],
            router_id=router.id,
            prompt_tokens=1,
            completion_tokens=1,
            cached_tokens=0,
        )

    @pytest.mark.asyncio
    async def test_should_use_provider_token_counts_when_provider_response_reports_usage(
        self, use_case, router, provider, payload, model_tokenizer, user_with_router_access
    ):
        # Arrange
        provider_data = ForwardingTestData(usage=Usage(prompt_tokens=67, completion_tokens=38, total_tokens=105))
        use_case.provider_client.forward.return_value = ProviderResponse(data=provider_data)
        use_case.usage_context.elapsed_ms.return_value = 12000
        expected_usage = Usage(
            prompt_tokens=67,
            completion_tokens=38,
            total_tokens=105,
            cost=0.000286,
            impacts=EnvironmentalImpacts(kgCO2eq=1.0, kWh=2.0),
        )

        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert
        assert isinstance(result, ProviderResponse)
        assert result.data.usage == expected_usage
        model_tokenizer.compute_tokens.assert_not_called()
        use_case.usage_context.record_usage.assert_called_once_with(usage=expected_usage, latency=12000, ttft=None)
        use_case.router_rate_limiter.update_rate_limit_state.assert_called_once_with(
            user_id=user_with_router_access.id,
            router_limits=[Limit(router_id=router.id, type=LimitType.RPM, value=100)],
            router_id=router.id,
            prompt_tokens=67,
            completion_tokens=38,
            cached_tokens=0,
        )

    @pytest.mark.asyncio
    async def test_should_keep_provider_cached_tokens_when_provider_response_reports_usage(self, use_case, router, payload, user_with_router_access):
        # Arrange
        provider_data = ForwardingTestData(
            usage=Usage(prompt_tokens=67, completion_tokens=38, total_tokens=105, prompt_tokens_details=PromptTokensDetails(cached_tokens=25))
        )
        use_case.provider_client.forward.return_value = ProviderResponse(data=provider_data)

        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert
        assert isinstance(result, ProviderResponse)
        assert result.data.usage.prompt_tokens_details.cached_tokens == 25

    @pytest.mark.asyncio
    async def test_should_record_usage_without_attaching_it_when_formatted_response_has_no_data(
        self, use_case, router, provider, payload, user_with_router_access
    ):
        # Arrange
        use_case.provider_client.forward.return_value = ProviderResponse(text="hello world")
        use_case.usage_context.elapsed_ms.return_value = 12000

        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert
        assert isinstance(result, ProviderResponse)
        assert result.data is None
        use_case.usage_context.record_usage.assert_called_once_with(
            usage=Usage(
                prompt_tokens=1,
                completion_tokens=1,
                total_tokens=2,
                cost=0.000006,
                impacts=EnvironmentalImpacts(kgCO2eq=1.0, kWh=2.0),
            ),
            latency=12000,
            ttft=None,
        )

    @pytest.mark.asyncio
    async def test_should_bill_no_completion_tokens_and_record_the_error_when_the_completion_cannot_be_tokenized(
        self, use_case, router, payload, model_tokenizer, user_with_router_access
    ):
        # Arrange
        model_tokenizer.compute_tokens.side_effect = None
        model_tokenizer.compute_tokens.return_value = TextNotTokenizableError()
        use_case.usage_context.elapsed_ms.return_value = 12000

        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=user_with_router_access, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert
        assert isinstance(result, ProviderResponse)
        assert result.data.usage.prompt_tokens == 1
        assert result.data.usage.completion_tokens == 0
        use_case.usage_context.record_error.assert_called_once_with(error="TextNotTokenizableError")
        use_case.usage_repository.save_record.assert_called_once_with(record=use_case.usage_context.get_record.return_value)
        use_case.router_rate_limiter.update_rate_limit_state.assert_called_once_with(
            user_id=user_with_router_access.id,
            router_limits=[Limit(router_id=router.id, type=LimitType.RPM, value=100)],
            router_id=router.id,
            prompt_tokens=1,
            completion_tokens=0,
            cached_tokens=0,
        )

    @pytest.mark.asyncio
    async def test_should_not_charge_rate_limits_when_user_is_admin(self, use_case, router, payload, admin_user):
        # Act
        result = await use_case._forward_request_to_provider(
            authenticated_user=admin_user, router=router, estimated_prompt_tokens=1, payload=payload, request_id=REQUEST_ID
        )

        # Assert
        assert isinstance(result, ProviderResponse)
        use_case.router_rate_limiter.update_rate_limit_state.assert_not_called()


class TestReserveProvider:
    @pytest.mark.asyncio
    async def test_should_try_the_next_provider_when_one_refuses(self, use_case):
        # Arrange
        full_provider = ProviderFactory(id=1, qos_limit=10)
        available_provider = ProviderFactory(id=2, qos_limit=10)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 0, 2: 1})
        use_case.router_concurrency_limiter.reserve.side_effect = [
            ProviderReservationRefused(),
            ProviderReservation(provider=available_provider, request_id=REQUEST_ID),
        ]

        # Act
        result = await use_case._reserve_provider(
            router=RouterFactory(providers=[available_provider, full_provider], qos_retries_before_reject=None), request_id=REQUEST_ID
        )

        # Assert
        assert result == ProviderReservation(provider=available_provider, request_id=REQUEST_ID)
        tried_providers = [
            reservation_attempt.kwargs["provider"] for reservation_attempt in use_case.router_concurrency_limiter.reserve.await_args_list
        ]
        assert tried_providers == [full_provider, available_provider]

    @pytest.mark.asyncio
    async def test_should_not_try_a_provider_when_it_is_closed(self, use_case):
        # Arrange
        closed_provider = ProviderFactory(id=1, qos_limit=0)
        open_provider = ProviderFactory(id=2, qos_limit=10)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={2: 0})
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=open_provider, request_id=REQUEST_ID)

        # Act
        await use_case._reserve_provider(
            router=RouterFactory(providers=[closed_provider, open_provider], qos_retries_before_reject=None), request_id=REQUEST_ID
        )

        # Assert
        use_case.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=REQUEST_ID, provider=open_provider, limit=QosLimit(None), router=ANY
        )

    @pytest.mark.asyncio
    async def test_should_not_enforce_the_provider_limit_when_the_router_has_no_retries_before_reject(self, use_case):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 0})
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=provider_with_limit, request_id=REQUEST_ID)

        # Act
        await use_case._reserve_provider(router=RouterFactory(providers=[provider_with_limit], qos_retries_before_reject=None), request_id=REQUEST_ID)

        # Assert
        use_case.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=REQUEST_ID, provider=provider_with_limit, limit=QosLimit(None), router=ANY
        )

    @pytest.mark.asyncio
    async def test_should_try_the_provider_with_the_lowest_load_rate_first_when_every_provider_has_a_limit(self, use_case):
        # Arrange
        idle_provider = ProviderFactory(id=1, qos_limit=10)
        busy_provider = ProviderFactory(id=2, qos_limit=10)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 0, 2: 5})
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=idle_provider, request_id=REQUEST_ID)

        # Act
        await use_case._reserve_provider(
            router=RouterFactory(providers=[idle_provider, busy_provider], qos_retries_before_reject=None), request_id=REQUEST_ID
        )

        # Assert
        use_case.router_concurrency_limiter.read_loads.assert_awaited_once_with(providers=[idle_provider, busy_provider])
        use_case.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=REQUEST_ID, provider=idle_provider, limit=QosLimit(None), router=ANY
        )

    @pytest.mark.asyncio
    async def test_should_shuffle_the_providers_without_reading_their_loads_when_a_provider_has_no_limit(self, use_case):
        # Arrange
        provider_without_limit = ProviderFactory(id=1, qos_limit=None)
        provider_with_limit = ProviderFactory(id=2, qos_limit=10)
        use_case.random_generator.sample.side_effect = lambda population, k: list(reversed(population))[:k]
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=provider_with_limit, request_id=REQUEST_ID)

        # Act
        await use_case._reserve_provider(
            router=RouterFactory(providers=[provider_without_limit, provider_with_limit], qos_retries_before_reject=None), request_id=REQUEST_ID
        )

        # Assert
        use_case.random_generator.sample.assert_called_once_with([provider_without_limit, provider_with_limit], k=2)
        use_case.router_concurrency_limiter.read_loads.assert_not_awaited()
        use_case.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=REQUEST_ID, provider=provider_with_limit, limit=QosLimit(None), router=ANY
        )

    @pytest.mark.asyncio
    async def test_should_forward_to_a_provider_without_reserving_it_when_it_has_no_limit(self, use_case):
        # Arrange
        provider_without_limit = ProviderFactory(id=1, qos_limit=None)

        # Act
        result = await use_case._reserve_provider(
            router=RouterFactory(providers=[provider_without_limit], qos_retries_before_reject=3), request_id=REQUEST_ID
        )

        # Assert
        assert result == ProviderReservation(provider=provider_without_limit, request_id=REQUEST_ID)
        use_case.router_concurrency_limiter.reserve.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_forward_to_a_random_open_provider_when_the_reservation_cannot_be_checked(self, use_case):
        # Arrange
        closed_provider = ProviderFactory(id=1, qos_limit=0)
        open_provider = ProviderFactory(id=2, qos_limit=10)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={2: 0})
        use_case.router_concurrency_limiter.reserve.return_value = ProviderLimitsCannotBeEnforced()

        # Act
        result = await use_case._reserve_provider(
            router=RouterFactory(providers=[closed_provider, open_provider], qos_retries_before_reject=3), request_id=REQUEST_ID
        )

        # Assert
        assert result == ProviderReservation(provider=open_provider, request_id=REQUEST_ID)
        use_case.random_generator.choice.assert_called_once_with([open_provider])
        use_case.router_concurrency_limiter.reserve.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_should_forward_to_a_random_open_provider_when_the_loads_cannot_be_read(self, use_case):
        # Arrange
        open_provider = ProviderFactory(id=1, qos_limit=10)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLimitsCannotBeEnforced()

        # Act
        result = await use_case._reserve_provider(
            router=RouterFactory(providers=[open_provider], qos_retries_before_reject=None), request_id=REQUEST_ID
        )

        # Assert
        assert result == ProviderReservation(provider=open_provider, request_id=REQUEST_ID)
        use_case.router_concurrency_limiter.reserve.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_refuse_at_once_without_retrying_when_every_provider_is_closed(self, use_case):
        # Arrange
        closed_provider = ProviderFactory(id=1, qos_limit=0)

        # Act
        result = await use_case._reserve_provider(
            router=RouterFactory(providers=[closed_provider], qos_retries_before_reject=3), request_id=REQUEST_ID
        )

        # Assert
        assert result == ProviderReservationRefused()
        use_case.router_waiting_queue.wait_for_capacity.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_reserve_without_joining_the_queue_when_a_provider_is_free_at_once(self, use_case):
        # Arrange
        closed_provider = ProviderFactory(id=1, qos_limit=0)
        open_provider = ProviderFactory(id=2, qos_limit=10)
        router = RouterFactory(providers=[closed_provider, open_provider], qos_retries_before_reject=3)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={2: 0})
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservation(provider=open_provider, request_id=REQUEST_ID)

        # Act
        await use_case._reserve_provider(router=router, request_id=REQUEST_ID)

        # Assert
        use_case.router_concurrency_limiter.reserve.assert_awaited_once_with(
            request_id=REQUEST_ID, provider=open_provider, limit=QosLimit(10), router=router
        )
        use_case.router_waiting_queue.join_queue.assert_not_awaited()
        use_case.router_waiting_queue.leave_queue.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_keep_its_place_in_the_queue_when_it_retries_until_a_provider_is_reserved(self, use_case):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        router = RouterFactory(providers=[provider_with_limit], qos_retries_before_reject=3)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        use_case.router_concurrency_limiter.reserve.side_effect = [
            ProviderReservationRefused(),
            ProviderReservationRefused(),
            ProviderReservation(provider=provider_with_limit, request_id=REQUEST_ID),
        ]

        # Act
        result = await use_case._reserve_provider(router=router, request_id=REQUEST_ID)

        # Assert
        assert result == ProviderReservation(provider=provider_with_limit, request_id=REQUEST_ID)
        assert use_case.router_waiting_queue.join_queue.await_args_list == [call(request_id=REQUEST_ID, router=router)] * 2
        use_case.router_waiting_queue.leave_queue.assert_awaited_once_with(request_id=REQUEST_ID, router=router)

    @pytest.mark.asyncio
    async def test_should_leave_the_queue_when_the_retries_are_exhausted(self, use_case):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        router = RouterFactory(providers=[provider_with_limit], qos_retries_before_reject=1)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()

        # Act
        result = await use_case._reserve_provider(router=router, request_id=REQUEST_ID)

        # Assert
        assert result == ProviderReservationRefused()
        use_case.router_waiting_queue.leave_queue.assert_awaited_once_with(request_id=REQUEST_ID, router=router)

    @pytest.mark.asyncio
    async def test_should_leave_the_queue_when_the_request_is_cancelled_while_waiting(self, use_case):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        router = RouterFactory(providers=[provider_with_limit], qos_retries_before_reject=3)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()
        use_case.router_waiting_queue.wait_for_capacity.side_effect = asyncio.CancelledError()

        # Act
        with pytest.raises(asyncio.CancelledError):
            await use_case._reserve_provider(router=router, request_id=REQUEST_ID)

        # Assert
        use_case.router_waiting_queue.leave_queue.assert_awaited_once_with(request_id=REQUEST_ID, router=router)

    @pytest.mark.asyncio
    async def test_should_not_join_the_queue_when_the_router_rejects_at_once(self, use_case):
        # Arrange
        provider_with_limit = ProviderFactory(id=1, qos_limit=1)
        use_case.router_concurrency_limiter.read_loads.return_value = ProviderLoads(load_by_provider_id={1: 1})
        use_case.router_concurrency_limiter.reserve.return_value = ProviderReservationRefused()

        # Act
        result = await use_case._reserve_provider(
            router=RouterFactory(providers=[provider_with_limit], qos_retries_before_reject=0), request_id=REQUEST_ID
        )

        # Assert
        assert result == ProviderReservationRefused()
        use_case.router_waiting_queue.join_queue.assert_not_awaited()
        use_case.router_waiting_queue.leave_queue.assert_not_awaited()


class TestExecute:
    @pytest.fixture(autouse=True)
    def mock_collaborator_methods(self, use_case, router, sample_data):
        formatted_response = ProviderResponse(data=sample_data)
        use_case._get_usable_router = AsyncMock(return_value=router)
        use_case._get_remaining_rate_limits = AsyncMock(return_value=RouterRateLimitState.unlimited())
        use_case._forward_request_to_provider = AsyncMock(return_value=formatted_response)

    @pytest.fixture
    def command(self, admin_user):
        return ForwardingTestCommand(payload=ForwardingTestPayload(), authenticated_user=admin_user, authenticated_key=KeyFactory())

    @pytest.mark.asyncio
    async def test_should_return_check_command_error_without_getting_the_router(self, use_case, command):
        # Arrange
        error = ForwardingTestPreconditionError()
        use_case._check_command = Mock(return_value=error)

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result is error
        use_case._check_command.assert_called_once_with(command=command)
        use_case._get_usable_router.assert_not_awaited()
        use_case.model_tokenizer.compute_tokens.assert_not_called()
        use_case._get_remaining_rate_limits.assert_not_awaited()
        use_case._forward_request_to_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_the_router_error_without_checking_rate_limits_or_forwarding(self, use_case, command, admin_user):
        # Arrange
        error = RouterNotFoundError(name="test-router")
        use_case._get_usable_router.return_value = error

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result is error
        use_case._get_usable_router.assert_awaited_once_with(authenticated_user=admin_user, model_name_or_alias="test-router")
        use_case.model_tokenizer.compute_tokens.assert_not_called()
        use_case._get_remaining_rate_limits.assert_not_awaited()
        use_case._forward_request_to_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_the_tokenizer_error_without_checking_rate_limits_or_forwarding_when_the_prompt_cannot_be_tokenized(
        self, use_case, command
    ):
        # Arrange
        error = TextNotTokenizableError()
        use_case.model_tokenizer.compute_tokens.side_effect = None
        use_case.model_tokenizer.compute_tokens.return_value = error

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result is error
        use_case.model_tokenizer.compute_tokens.assert_called_once_with(texts=["hello"])
        use_case._get_remaining_rate_limits.assert_not_awaited()
        use_case._forward_request_to_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_rate_limit_error_without_forwarding_the_request(self, use_case, command, admin_user, router):
        # Arrange
        error = RouterRateLimitExceededError(id=router.id, limit_type=LimitType.RPM, headers={})
        use_case._get_remaining_rate_limits.return_value = error

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result is error
        use_case.model_tokenizer.compute_tokens.assert_called_once_with(texts=["hello"])
        use_case._get_remaining_rate_limits.assert_awaited_once_with(authenticated_user=admin_user, router=router, estimated_prompt_tokens=1)
        use_case._forward_request_to_provider.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_the_provider_error(self, use_case, command, router):
        # Arrange
        error = TooBusyModelError(status_code=503, detail="busy")
        use_case._forward_request_to_provider.return_value = error

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result is error
        use_case._forward_request_to_provider.assert_awaited_once_with(
            authenticated_user=command.authenticated_user, router=router, estimated_prompt_tokens=1, payload=command.payload, request_id=REQUEST_ID
        )

    @pytest.mark.asyncio
    async def test_should_return_success_with_formatted_data_and_rate_limit_headers(self, use_case, command, sample_data):
        # Arrange
        rate_limit_state = RouterRateLimitState.unlimited()
        use_case._get_remaining_rate_limits.return_value = rate_limit_state

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert isinstance(result, ProviderRequestForwardingUseCaseSuccess)
        assert result.data is sample_data
        assert result.headers == rate_limit_state.build_limit_headers(1)
