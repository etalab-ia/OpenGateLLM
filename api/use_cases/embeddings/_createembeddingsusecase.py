from dataclasses import dataclass

from api.domain.embeddings.entities import CreateEmbeddingsBody, Embeddings
from api.domain.provider.entities import ProviderEndpoint
from api.domain.router.entities import RouterType
from api.use_cases.services import ForwardedResponse, ForwardingCommand, ProviderRequestForwarder, ProviderRequestForwardingError


class CreateEmbeddingsCommand(ForwardingCommand[CreateEmbeddingsBody]): ...


@dataclass
class CreateEmbeddingsUseCaseSuccess:
    data: Embeddings
    headers: dict[str, str]


type CreateEmbeddingsUseCaseResult = CreateEmbeddingsUseCaseSuccess | ProviderRequestForwardingError


class CreateEmbeddingsUseCase:
    def __init__(self, provider_request_forwarder: ProviderRequestForwarder) -> None:
        self.provider_request_forwarder = provider_request_forwarder

    async def execute(self, command: CreateEmbeddingsCommand) -> CreateEmbeddingsUseCaseResult:
        result = await self.provider_request_forwarder.forward(
            command=command, router_type=RouterType.TEXT_EMBEDDINGS_INFERENCE, endpoint=ProviderEndpoint.EMBEDDINGS
        )
        match result:
            case ForwardedResponse() as forwarded_response:
                return CreateEmbeddingsUseCaseSuccess(data=forwarded_response.response.data, headers=forwarded_response.headers)
            case error:
                return error
