from dataclasses import dataclass

from api.domain.provider.entities import ProviderEndpoint
from api.domain.rerank.entities import CreateRerankBody, Rerank
from api.domain.router.entities import RouterType
from api.use_cases.services import ForwardedResponse, ForwardingCommand, ProviderRequestForwarder, ProviderRequestForwardingError


class CreateRerankCommand(ForwardingCommand[CreateRerankBody]): ...


@dataclass
class CreateRerankUseCaseSuccess:
    data: Rerank
    headers: dict[str, str]


type CreateRerankUseCaseResult = CreateRerankUseCaseSuccess | ProviderRequestForwardingError


class CreateRerankUseCase:
    def __init__(self, provider_request_forwarder: ProviderRequestForwarder) -> None:
        self.provider_request_forwarder = provider_request_forwarder

    async def execute(self, command: CreateRerankCommand) -> CreateRerankUseCaseResult:
        result = await self.provider_request_forwarder.forward(
            command=command, router_type=RouterType.TEXT_CLASSIFICATION, endpoint=ProviderEndpoint.RERANK
        )
        match result:
            case ForwardedResponse() as forwarded_response:
                return CreateRerankUseCaseSuccess(data=forwarded_response.response.data, headers=forwarded_response.headers)
            case error:
                return error
