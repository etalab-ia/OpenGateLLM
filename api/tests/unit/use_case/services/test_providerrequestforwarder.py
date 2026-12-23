from unittest.mock import create_autospec
from uuid import uuid4

import pytest

from api.domain import ForwardablePayload
from api.domain.model.errors import TooBusyModelError
from api.domain.plan.entities import PlanPolicy
from api.domain.provider import ProviderClient
from api.domain.provider.entities import ProviderEndpoint, ProviderJsonResponse, ProviderResponse, ProviderType
from api.domain.provider.errors import NoAvailableProviderError, ProviderAdapterValidationRequestError
from api.domain.router import ProviderReservation
from api.domain.router.entities import RouterRateLimitState, RouterType
from api.domain.router.errors import RouterNotFoundError
from api.domain.usage import UsageContext
from api.domain.usage.entities import EnvironmentalImpacts, Usage
from api.domain.user.entities import UserPriority
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory, ProviderFactory, RouterFactory
from api.use_cases.services import (
    AdmittedRequest,
    ForwardedResponse,
    ForwardingCommand,
    ProviderRequestForwarder,
    ProviderReserver,
    RequestAdmitter,
    UsageBiller,
)

REQUEST_ID = uuid4().hex
ENDPOINT = ProviderEndpoint.CHAT_COMPLETIONS
ROUTER_TYPE = RouterType.TEXT_GENERATION
BILLED_USAGE = Usage(prompt_tokens=30, completion_tokens=10, total_tokens=40, impacts=EnvironmentalImpacts(kgCO2eq=1.0, kWh=2.0))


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


@pytest.fixture
def provider():
    return ProviderFactory(id=1, router_id=1, type=ProviderType.VLLM, model_name="vllm-model", qos_limit=10)


@pytest.fixture
def router(provider):
    return RouterFactory(id=1, name="test-router", type=ROUTER_TYPE, providers=[provider])


@pytest.fixture
def user():
    return AuthenticatedUserFactory(id=1, priority=UserPriority(2), without_permission=True, policies=[PlanPolicy(router_id=1, rpm=100)])


@pytest.fixture
def command(user):
    return ForwardingTestCommand(payload=ForwardingTestPayload(), authenticated_user=user, authenticated_key=KeyFactory())


@pytest.fixture
def rate_limit_state():
    return RouterRateLimitState.unlimited()


@pytest.fixture
def admitted_request(router, rate_limit_state):
    return AdmittedRequest(router=router, estimated_prompt_tokens=1, remaining_rate_limits=rate_limit_state)


@pytest.fixture
def mock_request_admitter(admitted_request):
    request_admitter = create_autospec(RequestAdmitter, instance=True, spec_set=True)
    request_admitter.admit.return_value = admitted_request
    return request_admitter


@pytest.fixture
def mock_provider_reserver(provider):
    provider_reserver = create_autospec(ProviderReserver, instance=True, spec_set=True)
    provider_reserver.reserve.return_value = ProviderReservation(provider=provider, request_id=REQUEST_ID)
    return provider_reserver


@pytest.fixture
def mock_provider_client():
    provider_client = create_autospec(ProviderClient, instance=True, spec_set=True)
    provider_client.forward.return_value = ProviderResponse(data=ForwardingTestData())
    return provider_client


@pytest.fixture
def mock_usage_biller():
    usage_biller = create_autospec(UsageBiller, instance=True, spec_set=True)
    usage_biller.bill.return_value = BILLED_USAGE
    return usage_biller


@pytest.fixture
def mock_usage_context():
    usage_context = create_autospec(UsageContext, instance=True, spec_set=True)
    usage_context.get_request_id.return_value = REQUEST_ID
    return usage_context


@pytest.fixture
def provider_request_forwarder(
    mock_provider_client, mock_provider_reserver, mock_request_admitter, mock_usage_biller, mock_usage_context
) -> ProviderRequestForwarder:
    return ProviderRequestForwarder(
        provider_client=mock_provider_client,
        provider_reserver=mock_provider_reserver,
        request_admitter=mock_request_admitter,
        usage_biller=mock_usage_biller,
        usage_context=mock_usage_context,
    )


async def _forward(provider_request_forwarder, command):
    return await provider_request_forwarder.forward(command=command, router_type=ROUTER_TYPE, endpoint=ENDPOINT)


class TestForward:
    @pytest.mark.asyncio
    async def test_should_return_the_admission_error_without_reserving_a_provider_when_the_request_is_not_admitted(
        self, provider_request_forwarder, command, mock_request_admitter, mock_provider_reserver
    ):
        # Arrange
        error = RouterNotFoundError(name="test-router")
        mock_request_admitter.admit.return_value = error

        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert result is error
        mock_request_admitter.admit.assert_awaited_once_with(command=command, router_type=ROUTER_TYPE)
        mock_provider_reserver.reserve.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_return_the_billed_response_and_the_rate_limit_headers_when_the_provider_answers(
        self,
        provider_request_forwarder,
        command,
        user,
        router,
        provider,
        rate_limit_state,
        mock_provider_client,
        mock_provider_reserver,
        mock_usage_biller,
        mock_usage_context,
    ):
        # Arrange
        mock_usage_context.elapsed_ms.return_value = 12000

        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert isinstance(result, ForwardedResponse)
        assert result.response.data.usage == BILLED_USAGE
        assert result.headers == rate_limit_state.build_limit_headers(1)
        mock_provider_reserver.reserve.assert_awaited_once_with(router=router, request_id=REQUEST_ID, priority=user.priority)
        mock_provider_reserver.release.assert_awaited_once_with(reservation=ProviderReservation(provider=provider, request_id=REQUEST_ID))
        forwarded_request = mock_provider_client.forward.call_args.kwargs["request"]
        assert forwarded_request.endpoint == ENDPOINT
        assert forwarded_request.payload == command.payload
        assert forwarded_request.id == REQUEST_ID
        mock_usage_context.record_provider.assert_called_once_with(provider_id=provider.id, provider_model_name=provider.model_name)
        mock_usage_biller.bill.assert_called_once_with(
            authenticated_user=user,
            router=router,
            provider=provider,
            estimated_prompt_tokens=1,
            completions=["world"],
            provider_usage=None,
            latency=12000,
        )

    @pytest.mark.asyncio
    async def test_should_bill_the_response_without_attaching_the_usage_when_the_response_has_no_data(
        self, provider_request_forwarder, command, mock_provider_client, mock_usage_biller
    ):
        # Arrange
        mock_provider_client.forward.return_value = ProviderResponse(text="hello world")

        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert isinstance(result, ForwardedResponse)
        assert result.response.data is None
        mock_usage_biller.bill.assert_called_once()

    @pytest.mark.parametrize(
        "provider_error",
        [
            ProviderAdapterValidationRequestError(provider_type=ProviderType.VLLM, errors=[{"msg": "invalid"}]),
            TooBusyModelError(status_code=503, detail="busy"),
        ],
        ids=["request rejected", "provider busy"],
    )
    @pytest.mark.asyncio
    async def test_should_return_the_provider_error_without_billing_when_the_provider_call_fails(
        self, provider_request_forwarder, command, provider, provider_error, mock_provider_client, mock_provider_reserver, mock_usage_biller
    ):
        # Arrange
        mock_provider_client.forward.return_value = provider_error

        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert result is provider_error
        mock_provider_reserver.release.assert_awaited_once_with(reservation=ProviderReservation(provider=provider, request_id=REQUEST_ID))
        mock_usage_biller.bill.assert_not_called()

    @pytest.mark.asyncio
    async def test_should_release_the_reservation_when_the_provider_call_raises(
        self, provider_request_forwarder, command, provider, mock_provider_client, mock_provider_reserver
    ):
        # Arrange
        mock_provider_client.forward.side_effect = TypeError("adapter blew up while converting the response")

        # Act
        with pytest.raises(TypeError):
            await _forward(provider_request_forwarder, command)

        # Assert
        mock_provider_reserver.release.assert_awaited_once_with(reservation=ProviderReservation(provider=provider, request_id=REQUEST_ID))

    @pytest.mark.asyncio
    async def test_should_return_the_error_without_calling_a_provider_when_no_provider_is_available(
        self, provider_request_forwarder, command, router, mock_provider_client, mock_provider_reserver
    ):
        # Arrange
        error = NoAvailableProviderError(router_id=router.id, retry_after=2)
        mock_provider_reserver.reserve.return_value = error

        # Act
        result = await _forward(provider_request_forwarder, command)

        # Assert
        assert result is error
        mock_provider_client.forward.assert_not_awaited()
        mock_provider_reserver.release.assert_not_awaited()
