from dataclasses import dataclass

from api.domain.provider.entities import ProviderEndpoint
from api.domain.response.entities import CreateResponsesBody, Response
from api.domain.router.entities import RouterType
from api.use_cases.services import ForwardedResponse, ForwardingCommand, ProviderRequestForwarder, ProviderRequestForwardingError


class CreateResponsesCommand(ForwardingCommand[CreateResponsesBody]): ...


@dataclass
class CreateResponsesUseCaseSuccess:
    data: Response
    headers: dict[str, str]


type CreateResponsesUseCaseResult = CreateResponsesUseCaseSuccess | ProviderRequestForwardingError


class CreateResponsesUseCase:
    def __init__(self, provider_request_forwarder: ProviderRequestForwarder) -> None:
        self.provider_request_forwarder = provider_request_forwarder

    async def execute(self, command: CreateResponsesCommand) -> CreateResponsesUseCaseResult:
        result = await self.provider_request_forwarder.forward(
            command=command, router_type=RouterType.TEXT_GENERATION, endpoint=ProviderEndpoint.RESPONSES
        )
        match result:
            case ForwardedResponse() as forwarded_response:
                return CreateResponsesUseCaseSuccess(data=forwarded_response.response.data, headers=forwarded_response.headers)
            case error:
                return error
