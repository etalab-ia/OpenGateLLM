from datetime import UTC, datetime
import re

import pytest

from api.domain import RouterType
from api.domain.model.errors import InconsistentModelMaxContextLengthError, InconsistentModelQosLimitError, InconsistentModelVectorSizeError
from api.domain.plan.entities import LimitType
from api.domain.provider.entities import ProviderCapabilities, ProviderType, QosLimit
from api.domain.provider.errors import InvalidProviderTypeError
from api.domain.router.entities import QosMaxWait, RouterRateLimitState, RpdRateLimitState, RpmRateLimitState, TpdRateLimitState, TpmRateLimitState
from api.tests.unit.use_case.factories import ProviderFactory, RouterFactory


class TestRouterHasProviders:
    def test_should_be_true_when_the_router_has_one_provider(self):
        # Arrange
        router = RouterFactory(providers=[ProviderFactory()])

        # Act & Assert
        assert router.has_providers is True

    def test_should_be_false_when_the_router_has_no_provider(self):
        # Arrange
        router = RouterFactory(providers=[])

        # Act & Assert
        assert router.has_providers is False


class TestRouterCapabilities:
    def test_should_be_the_capabilities_of_the_first_provider_when_the_router_has_providers(self):
        # Arrange
        router = RouterFactory(
            providers=[ProviderFactory(id=1, vector_size=768, max_context_length=512), ProviderFactory(id=2, vector_size=768, max_context_length=512)]
        )

        # Act & Assert
        assert (router.vector_size, router.max_context_length) == (768, 512)

    def test_should_be_none_when_the_router_has_no_provider(self):
        # Arrange
        router = RouterFactory(providers=[])

        # Act & Assert
        assert (router.vector_size, router.max_context_length) == (None, None)


class TestRouterIsCompatibleWithProviderType:
    @pytest.mark.parametrize(("router_type", "expected"), [(RouterType.TEXT_EMBEDDINGS_INFERENCE, True), (RouterType.TEXT_GENERATION, False)])
    def test_should_be_compatible_with_a_provider_type_only_when_the_router_type_allows_it(self, router_type, expected):
        # Arrange
        router = RouterFactory(type=router_type)

        # Act & Assert
        assert router.is_compatible_with_provider_type(ProviderType.TEI) is expected


class TestRouterCheckProviderToCreate:
    @pytest.fixture
    def router(self):
        return RouterFactory(id=1, name="my-router", providers=[ProviderFactory(vector_size=768, max_context_length=512, qos_limit=5)])

    def test_should_return_nothing_when_the_provider_is_consistent(self, router):
        # Act & Assert
        assert router.check_provider_to_create(ProviderCapabilities(vector_size=768, max_context_length=512), qos_limit=QosLimit(10)) is None

    def test_should_return_nothing_whatever_the_capabilities_when_the_router_has_no_provider(self):
        # Arrange
        router = RouterFactory(providers=[])

        # Act & Assert
        assert router.check_provider_to_create(ProviderCapabilities(vector_size=768, max_context_length=4096), qos_limit=QosLimit(None)) is None

    def test_should_return_inconsistent_vector_size_error_when_the_vector_sizes_differ(self, router):
        # Act
        result = router.check_provider_to_create(ProviderCapabilities(vector_size=384, max_context_length=512), qos_limit=QosLimit(10))

        # Assert
        assert result == InconsistentModelVectorSizeError(expected_vector_size=768, actual_vector_size=384, router_name="my-router")

    def test_should_return_inconsistent_max_context_length_error_when_the_max_context_lengths_differ(self, router):
        # Act
        result = router.check_provider_to_create(ProviderCapabilities(vector_size=768, max_context_length=1024), qos_limit=QosLimit(10))

        # Assert
        assert result == InconsistentModelMaxContextLengthError(
            expected_max_context_length=512, actual_max_context_length=1024, router_name="my-router"
        )

    def test_should_return_inconsistent_qos_limit_error_when_the_limit_mixes_open_providers_with_and_without_one(self, router):
        # Act
        result = router.check_provider_to_create(ProviderCapabilities(vector_size=768, max_context_length=512), qos_limit=QosLimit(None))

        # Assert
        assert result == InconsistentModelQosLimitError(router_id=1, router_name="my-router")


class TestRouterCheckCapabilities:
    def test_should_return_nothing_when_the_capabilities_are_those_of_the_router(self):
        # Arrange
        provider = ProviderFactory(max_context_length=512, vector_size=768)
        router = RouterFactory(providers=[provider])

        # Act & Assert
        assert router.check_capabilities(ProviderCapabilities(max_context_length=512, vector_size=768)) is None

    def test_should_return_inconsistent_vector_size_error_when_the_vector_size_differs_from_the_router(self):
        # Arrange
        provider = ProviderFactory(max_context_length=512, vector_size=768)
        router = RouterFactory(name="my-router", providers=[provider])

        # Act
        result = router.check_capabilities(ProviderCapabilities(max_context_length=512, vector_size=1024))

        # Assert
        assert result == InconsistentModelVectorSizeError(actual_vector_size=1024, expected_vector_size=768, router_name="my-router")

    def test_should_return_inconsistent_max_context_length_error_when_the_max_context_length_differs_from_the_router(self):
        # Arrange
        provider = ProviderFactory(max_context_length=512, vector_size=768)
        router = RouterFactory(name="my-router", providers=[provider])

        # Act
        result = router.check_capabilities(ProviderCapabilities(max_context_length=1024, vector_size=768))

        # Assert
        assert result == InconsistentModelMaxContextLengthError(
            actual_max_context_length=1024, expected_max_context_length=512, router_name="my-router"
        )


class TestRouterCheckQosLimit:
    def test_should_accept_removing_the_limit_of_the_only_provider_of_a_router(self):
        # Arrange
        provider = ProviderFactory(qos_limit=5)
        router = RouterFactory(providers=[provider])

        # Act & Assert
        assert router.check_qos_limit(provider.with_qos_limit(QosLimit(None))) is None

    def test_should_return_inconsistent_qos_limit_error_when_the_limit_mixes_open_providers_with_and_without_one(self):
        # Arrange
        provider = ProviderFactory(qos_limit=5)
        router = RouterFactory(id=1, name="my-router", providers=[provider, ProviderFactory(qos_limit=5)])

        # Act & Assert
        assert router.check_qos_limit(provider.with_qos_limit(QosLimit(None))) == InconsistentModelQosLimitError(router_id=1, router_name="my-router")

    def test_should_accept_a_closed_provider_in_a_mixed_router(self):
        # Arrange
        provider = ProviderFactory(qos_limit=5)
        router = RouterFactory(providers=[provider, ProviderFactory(qos_limit=5), ProviderFactory(qos_limit=None)])

        # Act & Assert
        assert router.check_qos_limit(provider.with_qos_limit(QosLimit(0))) is None


class TestRouterCheckProvider:
    def test_should_return_inconsistent_qos_limit_error_when_the_limit_mixes_open_providers_with_and_without_one(self):
        # Arrange
        provider = ProviderFactory(qos_limit=5)
        router = RouterFactory(id=1, name="my-router", providers=[provider, ProviderFactory(qos_limit=5)])

        # Act & Assert
        assert router.check_provider(provider.with_qos_limit(QosLimit(None))) == InconsistentModelQosLimitError(router_id=1, router_name="my-router")

    def test_should_return_invalid_provider_type_error_when_a_provider_of_an_incompatible_type_joins_the_router(self):
        # Arrange
        router = RouterFactory(type=RouterType.TEXT_GENERATION, providers=[])
        provider = ProviderFactory(type=ProviderType.TEI)

        # Act & Assert
        assert router.check_provider(provider) == InvalidProviderTypeError(
            provider_type=ProviderType.TEI.value, router_type=RouterType.TEXT_GENERATION.value
        )

    def test_should_check_the_capabilities_when_a_provider_joins_the_router(self):
        # Arrange
        router = RouterFactory(
            type=RouterType.TEXT_GENERATION, name="my-router", providers=[ProviderFactory(vector_size=None, max_context_length=512)]
        )
        provider = ProviderFactory(type=ProviderType.VLLM, vector_size=None, max_context_length=1024)

        # Act & Assert
        assert router.check_provider(provider) == InconsistentModelMaxContextLengthError(
            expected_max_context_length=512, actual_max_context_length=1024, router_name="my-router"
        )


class TestRouterWithUpdatedProviders:
    def test_should_replace_the_providers_with_the_same_id(self):
        # Arrange
        first, second = ProviderFactory(id=1), ProviderFactory(id=2)
        router = RouterFactory(providers=[first, second])

        # Act
        updated_router = router.with_updated_providers([second.with_timeout(120)])

        # Assert
        assert list(updated_router.providers) == [first, second.with_timeout(120)]


class TestRouterEnforcesLimits:
    @pytest.mark.parametrize(("qos_max_wait_seconds", "expected"), [(None, False), (0, True), (2.5, True)])
    def test_should_be_true_only_when_a_max_wait_is_set(self, qos_max_wait_seconds, expected):
        # Arrange
        router = RouterFactory(qos_max_wait_seconds=qos_max_wait_seconds)

        # Act & Assert
        assert router.enforces_limits is expected


class TestQosMaxWaitDeadlineFrom:
    @pytest.mark.parametrize(("seconds", "expected_deadline"), [(None, 10), (0, 10), (2.5, 12.5)])
    def test_should_add_the_wait_to_now_when_the_deadline_is_set(self, seconds, expected_deadline):
        # Act & Assert
        assert QosMaxWait(seconds).deadline_from(now=10) == expected_deadline


class TestQosMaxWaitShortestRetryAfterSeconds:
    @pytest.mark.parametrize(("seconds", "expected_retry_after"), [(None, 1), (0, 1), (0.4, 1), (2.5, 3)])
    def test_should_round_the_wait_up_to_at_least_one_second_when_suggesting_a_retry(self, seconds, expected_retry_after):
        # Act & Assert
        assert QosMaxWait(seconds).shortest_retry_after_seconds == expected_retry_after


class TestRouterEnforcedQosLimit:
    def test_should_return_the_limit_of_the_provider_when_the_router_enforces_limits(self):
        # Arrange
        provider = ProviderFactory(qos_limit=10)
        router = RouterFactory(providers=[provider], qos_max_wait_seconds=0)

        # Act & Assert
        assert router.enforced_qos_limit(provider) == QosLimit(10)

    def test_should_return_an_unlimited_limit_when_the_router_does_not_enforce_limits(self):
        # Arrange
        provider = ProviderFactory(qos_limit=10)
        router = RouterFactory(providers=[provider], qos_max_wait_seconds=None)

        # Act & Assert
        assert router.enforced_qos_limit(provider).is_unlimited


class TestRouterRateLimitStateExceededLimits:
    @staticmethod
    def _state_with_tpm(remaining: int) -> RouterRateLimitState:
        state = RouterRateLimitState.unlimited()
        state.tpm = TpmRateLimitState(value=100, remaining=remaining)
        return state

    @staticmethod
    def _state_with_tpd(remaining: int) -> RouterRateLimitState:
        state = RouterRateLimitState.unlimited()
        state.tpd = TpdRateLimitState(value=1_000, remaining=remaining)
        return state

    def test_should_report_tpm_when_the_prompt_is_larger_than_the_remaining_tokens(self):
        # Arrange
        state = self._state_with_tpm(remaining=9)

        # Act & Assert
        assert state.exceeded_limits(prompt_tokens=10) == [LimitType.TPM]

    def test_should_report_nothing_when_the_prompt_is_worth_exactly_the_remaining_tokens(self):
        # Arrange
        state = self._state_with_tpm(remaining=10)

        # Act & Assert
        assert state.exceeded_limits(prompt_tokens=10) == []

    def test_should_report_tpm_when_a_prompt_worth_no_token_meets_an_empty_window(self):
        # Arrange
        state = self._state_with_tpm(remaining=0)

        # Act & Assert
        assert state.exceeded_limits(prompt_tokens=0) == [LimitType.TPM]

    def test_should_report_tpd_when_the_prompt_is_larger_than_the_remaining_daily_tokens(self):
        # Arrange
        state = self._state_with_tpd(remaining=9)

        # Act & Assert
        assert state.exceeded_limits(prompt_tokens=10) == [LimitType.TPD]

    def test_should_report_nothing_when_no_limit_is_configured(self):
        # Arrange
        state = RouterRateLimitState.unlimited()

        # Act & Assert
        assert state.exceeded_limits(prompt_tokens=10_000) == []


class TestRouterRateLimitStateBuildLimitHeaders:
    @staticmethod
    def _duration_to_seconds(duration: str) -> int:
        hours = re.search(r"(\d+)h", duration)
        minutes = re.search(r"(\d+)m", duration)
        seconds = re.search(r"(\d+)s", duration)
        return (
            (int(hours.group(1)) if hours else 0) * 3600 + (int(minutes.group(1)) if minutes else 0) * 60 + (int(seconds.group(1)) if seconds else 0)
        )

    def test_should_report_the_requests_window_with_the_lowest_remaining(self):
        # Arrange
        state = RouterRateLimitState.unlimited()
        state.rpm = RpmRateLimitState(value=10, remaining=5, reset=0)
        state.rpd = RpdRateLimitState(value=1_000, remaining=500, reset=0)

        # Act
        headers = state.build_limit_headers(prompt_tokens=0)

        # Assert
        assert headers["x-ratelimit-limit-requests"] == "10"
        assert headers["x-ratelimit-remaining-requests"] == "4"

    def test_should_report_the_tokens_window_with_the_lowest_remaining(self):
        # Arrange
        state = RouterRateLimitState.unlimited()
        state.tpm = TpmRateLimitState(value=100, remaining=50, reset=0)
        state.tpd = TpdRateLimitState(value=1_000, remaining=500, reset=0)

        # Act
        headers = state.build_limit_headers(prompt_tokens=10)

        # Assert
        assert headers["x-ratelimit-limit-tokens"] == "100"
        assert headers["x-ratelimit-remaining-tokens"] == "40"

    def test_should_subtract_the_current_request_and_the_prompt_tokens_from_remaining(self):
        # Arrange
        state = RouterRateLimitState.unlimited()
        state.rpm = RpmRateLimitState(value=10, remaining=10, reset=0)
        state.tpm = TpmRateLimitState(value=100, remaining=100, reset=0)

        # Act
        headers = state.build_limit_headers(prompt_tokens=10)

        # Assert
        assert headers["x-ratelimit-remaining-requests"] == "9"
        assert headers["x-ratelimit-remaining-tokens"] == "90"

    def test_should_not_subtract_the_current_request_when_it_is_not_charged(self):
        # Arrange
        state = RouterRateLimitState.unlimited()
        state.rpm = RpmRateLimitState(value=10, remaining=5, reset=0)
        state.tpm = TpmRateLimitState(value=100, remaining=50, reset=0)

        # Act
        headers = state.build_limit_headers(prompt_tokens=100, charged=False)

        # Assert
        assert headers["x-ratelimit-remaining-requests"] == "5"
        assert headers["x-ratelimit-remaining-tokens"] == "50"

    def test_should_floor_remaining_at_zero(self):
        # Arrange
        state = RouterRateLimitState.unlimited()
        state.rpm = RpmRateLimitState(value=10, remaining=0, reset=0)

        # Act
        headers = state.build_limit_headers(prompt_tokens=0)

        # Assert
        assert headers["x-ratelimit-remaining-requests"] == "0"

    def test_should_report_the_full_period_as_reset_when_the_window_has_not_started(self):
        # Arrange
        state = RouterRateLimitState.unlimited()
        state.rpm = RpmRateLimitState(value=10, remaining=10, reset=0)
        state.tpd = TpdRateLimitState(value=1_000, remaining=1_000, reset=0)

        # Act
        headers = state.build_limit_headers(prompt_tokens=0)

        # Assert
        assert headers["x-ratelimit-reset-requests"] == "1m0s"
        assert headers["x-ratelimit-reset-tokens"] == "24h0m0s"

    def test_should_not_fall_back_to_the_period_when_the_reset_is_merely_in_the_past(self):
        # Arrange
        state = RouterRateLimitState.unlimited()
        state.rpm = RpmRateLimitState(value=10, remaining=10, reset=int(datetime.now(UTC).timestamp()))

        # Act
        headers = state.build_limit_headers(prompt_tokens=0)

        # Assert
        assert headers["x-ratelimit-reset-requests"] == "0s"

    def test_should_report_seconds_until_reset_when_the_window_has_started(self):
        # Arrange
        state = RouterRateLimitState.unlimited()
        state.rpm = RpmRateLimitState(value=10, remaining=10, reset=int(datetime.now(UTC).timestamp()) + 3_600)

        # Act
        headers = state.build_limit_headers(prompt_tokens=0)

        # Assert
        assert 3_598 <= self._duration_to_seconds(headers["x-ratelimit-reset-requests"]) <= 3_600

    def test_should_only_report_the_families_with_a_configured_limit(self):
        # Arrange
        state = RouterRateLimitState.unlimited()
        state.rpm = RpmRateLimitState(value=10, remaining=10, reset=0)

        # Act
        headers = state.build_limit_headers(prompt_tokens=0)

        # Assert
        assert set(headers) == {"x-ratelimit-limit-requests", "x-ratelimit-remaining-requests", "x-ratelimit-reset-requests"}

    def test_should_report_no_headers_when_no_limit_is_configured(self):
        # Arrange
        state = RouterRateLimitState.unlimited()

        # Act
        headers = state.build_limit_headers(prompt_tokens=10)

        # Assert
        assert headers == {}
