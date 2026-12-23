from dataclasses import dataclass
from unittest.mock import Mock, create_autospec

import pytest

from api.domain import ForwardablePayload
from api.domain.model.errors import TooBusyModelError
from api.domain.provider.entities import ProviderEndpoint, ProviderJsonResponse, ProviderResponse
from api.domain.router.entities import RouterType
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory
from api.use_cases._providerrequestforwardingusecase import ProviderRequestForwardingUseCase
from api.use_cases.services import (
    ForwardedResponse,
    ForwardingCommand,
    ProviderRequestForwarder,
    ProviderRequestForwardingUseCaseResult,
    ProviderRequestForwardingUseCaseSuccess,
)

HEADERS = {"x-ratelimit-remaining-requests": "99"}


class ForwardingTestPayload(ForwardablePayload):
    model: str | None = "test-router"

    def get_prompts(self) -> list[str]:
        return ["hello"]


class ForwardingTestData(ProviderJsonResponse):
    id: str = "req-1"


class ForwardingTestCommand(ForwardingCommand[ForwardingTestPayload]): ...


@dataclass
class ForwardingTestPreconditionError:
    """Stands for the error a subclass returns from `_check_command` — `AudioFileSizeLimitExceededError` is the real one."""


class ForwardingTestUseCase(ProviderRequestForwardingUseCase[ForwardingTestCommand, ProviderRequestForwardingUseCaseResult[ForwardingTestData]]):
    ROUTER_TYPE = RouterType.TEXT_GENERATION
    ENDPOINT = ProviderEndpoint.CHAT_COMPLETIONS


@pytest.fixture
def sample_data():
    return ForwardingTestData()


@pytest.fixture
def mock_provider_request_forwarder(sample_data):
    provider_request_forwarder = create_autospec(ProviderRequestForwarder, instance=True, spec_set=True)
    provider_request_forwarder.forward.return_value = ForwardedResponse(response=ProviderResponse(data=sample_data), headers=HEADERS)
    return provider_request_forwarder


@pytest.fixture
def use_case(mock_provider_request_forwarder) -> ForwardingTestUseCase:
    return ForwardingTestUseCase(provider_request_forwarder=mock_provider_request_forwarder)


@pytest.fixture
def command():
    return ForwardingTestCommand(
        payload=ForwardingTestPayload(), authenticated_user=AuthenticatedUserFactory(id=1, admin=True), authenticated_key=KeyFactory()
    )


class TestExecute:
    @pytest.mark.asyncio
    async def test_should_return_the_check_command_error_without_forwarding_when_the_command_is_refused(
        self, use_case, command, mock_provider_request_forwarder
    ):
        # Arrange
        error = ForwardingTestPreconditionError()
        use_case._check_command = Mock(return_value=error)

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result is error
        use_case._check_command.assert_called_once_with(command=command)
        mock_provider_request_forwarder.forward.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_forward_to_the_router_type_and_endpoint_of_the_use_case_and_return_the_data_with_the_headers(
        self, use_case, command, sample_data, mock_provider_request_forwarder
    ):
        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result == ProviderRequestForwardingUseCaseSuccess(data=sample_data, headers=HEADERS)
        mock_provider_request_forwarder.forward.assert_awaited_once_with(
            command=command, router_type=ForwardingTestUseCase.ROUTER_TYPE, endpoint=ForwardingTestUseCase.ENDPOINT
        )

    @pytest.mark.asyncio
    async def test_should_return_the_forwarding_error_when_the_request_fails(self, use_case, command, mock_provider_request_forwarder):
        # Arrange
        error = TooBusyModelError(status_code=503, detail="busy")
        mock_provider_request_forwarder.forward.return_value = error

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result is error
