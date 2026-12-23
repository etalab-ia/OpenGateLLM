from typing import ClassVar

from api.domain.provider.entities import ProviderEndpoint, ProviderResponse
from api.domain.router.entities import RouterType
from api.use_cases.services import ForwardedResponse, ForwardingCommand, ProviderRequestForwarder, ProviderRequestForwardingUseCaseSuccess


class ProviderRequestForwardingUseCase[TCommand: ForwardingCommand, TResult]:
    ROUTER_TYPE: ClassVar[RouterType]
    ENDPOINT: ClassVar[ProviderEndpoint]

    def __init__(self, provider_request_forwarder: ProviderRequestForwarder) -> None:
        self.provider_request_forwarder = provider_request_forwarder

    async def execute(self, command: TCommand) -> TResult:
        if (error := self._check_command(command=command)) is not None:
            return error

        result = await self.provider_request_forwarder.forward(command=command, router_type=self.ROUTER_TYPE, endpoint=self.ENDPOINT)
        match result:
            case ForwardedResponse() as forwarded_response:
                return self._build_success(command=command, response=forwarded_response.response, headers=forwarded_response.headers)
            case error:
                return error

    def _check_command(self, command: TCommand) -> TResult | None:
        return None

    def _build_success(self, command: TCommand, response: ProviderResponse, headers: dict[str, str]) -> TResult:
        return ProviderRequestForwardingUseCaseSuccess(data=response.data, headers=headers)
