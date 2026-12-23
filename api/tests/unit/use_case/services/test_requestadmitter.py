from unittest.mock import create_autospec

import pytest

from api.domain import ForwardablePayload
from api.domain.model import ModelTokenizer
from api.domain.model.errors import TextNotTokenizableError
from api.domain.plan.entities import LimitType, PlanPolicy
from api.domain.router import RouterRateLimiter, RouterRepository
from api.domain.router.entities import RouterRateLimitState, RouterType, RpmRateLimitState, TpmRateLimitState
from api.domain.router.errors import RouterHasNoProvidersError, RouterHasWrongTypeError, RouterNotFoundError, RouterRateLimitExceededError
from api.domain.usage import UsageContext
from api.domain.user.errors import UserHasNoAccessToRouterError
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory, ProviderFactory, RouterFactory
from api.use_cases.services import AdmittedRequest, ForwardingCommand, RequestAdmitter


class AdmissionTestPayload(ForwardablePayload):
    model: str | None = "test-router"

    def get_prompts(self) -> list[str]:
        return ["hello"]


class AdmissionTestCommand(ForwardingCommand[AdmissionTestPayload]): ...


@pytest.fixture
def mock_model_tokenizer():
    tokenizer = create_autospec(ModelTokenizer, instance=True, spec_set=True)
    tokenizer.compute_tokens.side_effect = lambda texts: len(texts)
    return tokenizer


@pytest.fixture
def mock_router_rate_limiter():
    return create_autospec(RouterRateLimiter, instance=True, spec_set=True)


@pytest.fixture
def mock_router_repository():
    return create_autospec(RouterRepository, instance=True, spec_set=True)


@pytest.fixture
def mock_usage_context():
    return create_autospec(UsageContext, instance=True, spec_set=True)


@pytest.fixture
def request_admitter(mock_model_tokenizer, mock_router_rate_limiter, mock_router_repository, mock_usage_context) -> RequestAdmitter:
    return RequestAdmitter(
        model_tokenizer=mock_model_tokenizer,
        router_rate_limiter=mock_router_rate_limiter,
        router_repository=mock_router_repository,
        usage_context=mock_usage_context,
    )


@pytest.fixture
def router():
    return RouterFactory(id=1, name="test-router", type=RouterType.TEXT_GENERATION, providers=[ProviderFactory(id=1, router_id=1)])


@pytest.fixture
def admin_user():
    return AuthenticatedUserFactory(id=1, admin=True)


@pytest.fixture
def user_with_router_access():
    return AuthenticatedUserFactory(
        id=1,
        without_permission=True,
        policies=[PlanPolicy(router_id=1, rpm=100), PlanPolicy(router_id=999, tpm=50)],
    )


def _command(user) -> AdmissionTestCommand:
    return AdmissionTestCommand(payload=AdmissionTestPayload(), authenticated_user=user, authenticated_key=KeyFactory())


class TestAdmit:
    @pytest.mark.asyncio
    async def test_should_admit_the_request_when_every_check_passes(
        self,
        request_admitter,
        user_with_router_access,
        router,
        mock_router_repository,
        mock_usage_context,
        mock_model_tokenizer,
        mock_router_rate_limiter,
    ):
        # Arrange
        mock_router_repository.get_router_by_name_or_alias.return_value = router
        rate_limit_state = RouterRateLimitState.unlimited()
        mock_router_rate_limiter.get_rate_limit_state.return_value = rate_limit_state

        # Act
        result = await request_admitter.admit(command=_command(user_with_router_access), router_type=RouterType.TEXT_GENERATION)

        # Assert
        assert result == AdmittedRequest(router=router, estimated_prompt_tokens=1, remaining_rate_limits=rate_limit_state)
        assert result.build_limit_headers() == rate_limit_state.build_limit_headers(1)
        mock_router_repository.get_router_by_name_or_alias.assert_awaited_once_with(name_or_alias="test-router")
        mock_usage_context.record_router.assert_called_once_with(router_id=router.id, router_name=router.name)
        mock_model_tokenizer.compute_tokens.assert_called_once_with(texts=["hello"])
        mock_router_rate_limiter.get_rate_limit_state.assert_awaited_once_with(
            user_id=user_with_router_access.id,
            router_policy=PlanPolicy(router_id=1, rpm=100),
        )


class TestAdmitRouter:
    @pytest.mark.asyncio
    async def test_should_return_the_repository_error_without_counting_the_prompt_when_the_router_does_not_exist(
        self, request_admitter, admin_user, mock_router_repository, mock_usage_context, mock_model_tokenizer
    ):
        # Arrange
        mock_router_repository.get_router_by_name_or_alias.return_value = RouterNotFoundError(name="test-router")

        # Act
        result = await request_admitter.admit(command=_command(admin_user), router_type=RouterType.TEXT_GENERATION)

        # Assert
        assert isinstance(result, RouterNotFoundError)
        mock_router_repository.get_router_by_name_or_alias.assert_awaited_once_with(name_or_alias="test-router")
        mock_usage_context.record_router.assert_not_called()
        mock_model_tokenizer.compute_tokens.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_return_router_has_no_providers_error_when_the_router_has_no_providers(
        self, request_admitter, admin_user, mock_router_repository, mock_usage_context
    ):
        # Arrange
        router = RouterFactory(id=1, name="test-router", type=RouterType.TEXT_GENERATION, providers=[])
        mock_router_repository.get_router_by_name_or_alias.return_value = router

        # Act
        result = await request_admitter.admit(command=_command(admin_user), router_type=RouterType.TEXT_GENERATION)

        # Assert
        assert result == RouterHasNoProvidersError(id=1)
        mock_usage_context.record_router.assert_called_once_with(router_id=router.id, router_name=router.name)

    @pytest.mark.asyncio
    async def test_should_return_router_has_wrong_type_error_when_the_router_type_does_not_match(
        self, request_admitter, admin_user, router, mock_router_repository
    ):
        # Arrange
        mock_router_repository.get_router_by_name_or_alias.return_value = router

        # Act
        result = await request_admitter.admit(command=_command(admin_user), router_type=RouterType.TEXT_EMBEDDINGS_INFERENCE)

        # Assert
        assert isinstance(result, RouterHasWrongTypeError)
        assert result.actual_type == RouterType.TEXT_GENERATION
        assert result.expected_type == RouterType.TEXT_EMBEDDINGS_INFERENCE

    @pytest.mark.asyncio
    async def test_should_return_user_has_no_access_error_when_the_user_cannot_access_the_router(
        self, request_admitter, router, mock_router_repository
    ):
        # Arrange
        user = AuthenticatedUserFactory(id=1, without_permission=True, policies=[])
        mock_router_repository.get_router_by_name_or_alias.return_value = router

        # Act
        result = await request_admitter.admit(command=_command(user), router_type=RouterType.TEXT_GENERATION)

        # Assert
        assert result == UserHasNoAccessToRouterError(id=router.id)


class TestAdmitPrompt:
    @pytest.mark.asyncio
    async def test_should_return_the_tokenizer_error_without_checking_the_rate_limits_when_the_prompt_cannot_be_tokenized(
        self, request_admitter, user_with_router_access, router, mock_router_repository, mock_model_tokenizer, mock_router_rate_limiter
    ):
        # Arrange
        mock_router_repository.get_router_by_name_or_alias.return_value = router
        error = TextNotTokenizableError()
        mock_model_tokenizer.compute_tokens.side_effect = None
        mock_model_tokenizer.compute_tokens.return_value = error

        # Act
        result = await request_admitter.admit(command=_command(user_with_router_access), router_type=RouterType.TEXT_GENERATION)

        # Assert
        assert result is error
        mock_model_tokenizer.compute_tokens.assert_called_once_with(texts=["hello"])
        mock_router_rate_limiter.get_rate_limit_state.assert_not_awaited()


class TestAdmitRateLimits:
    @pytest.fixture(autouse=True)
    def configure_router(self, router, mock_router_repository):
        mock_router_repository.get_router_by_name_or_alias.return_value = router

    @pytest.mark.asyncio
    async def test_should_admit_without_calling_the_limiter_when_the_user_is_an_administrator(
        self, request_admitter, admin_user, mock_router_rate_limiter
    ):
        # Act
        result = await request_admitter.admit(command=_command(admin_user), router_type=RouterType.TEXT_GENERATION)

        # Assert
        assert result.remaining_rate_limits == RouterRateLimitState.unlimited()
        mock_router_rate_limiter.get_rate_limit_state.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_rate_limit_exceeded_error_when_a_limit_is_exceeded(
        self, request_admitter, user_with_router_access, router, mock_router_rate_limiter
    ):
        # Arrange
        rate_limit_state = RouterRateLimitState.unlimited()
        rate_limit_state.rpm = RpmRateLimitState(value=10, remaining=0, reset=0)
        mock_router_rate_limiter.get_rate_limit_state.return_value = rate_limit_state

        # Act
        result = await request_admitter.admit(command=_command(user_with_router_access), router_type=RouterType.TEXT_GENERATION)

        # Assert
        assert isinstance(result, RouterRateLimitExceededError)
        assert result.id == router.id
        assert result.limit_type == LimitType.RPM
        assert result.headers == rate_limit_state.build_limit_headers(1)
        mock_router_rate_limiter.get_rate_limit_state.assert_awaited_once_with(
            user_id=user_with_router_access.id,
            router_policy=PlanPolicy(router_id=1, rpm=100),
        )

    @pytest.mark.asyncio
    async def test_should_return_rate_limit_exceeded_error_when_the_prompt_exceeds_the_remaining_tokens(
        self, request_admitter, user_with_router_access, router, mock_router_rate_limiter, mock_model_tokenizer
    ):
        # Arrange
        mock_model_tokenizer.compute_tokens.side_effect = None
        mock_model_tokenizer.compute_tokens.return_value = 10
        rate_limit_state = RouterRateLimitState.unlimited()
        rate_limit_state.tpm = TpmRateLimitState(value=100, remaining=9, reset=0)
        mock_router_rate_limiter.get_rate_limit_state.return_value = rate_limit_state

        # Act
        result = await request_admitter.admit(command=_command(user_with_router_access), router_type=RouterType.TEXT_GENERATION)

        # Assert
        assert isinstance(result, RouterRateLimitExceededError)
        assert result.id == router.id
        assert result.limit_type == LimitType.TPM
        assert result.headers["x-ratelimit-remaining-tokens"] == "9"
