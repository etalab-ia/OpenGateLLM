from api.domain.provider.entities import ProviderEndpoint
from api.domain.response.entities import CreateResponsesBody, Response
from api.domain.router.entities import RouterType
from api.use_cases._providerrequestforwardingusecase import (
    ForwardingCommand,
    ProviderRequestForwardingUseCase,
    ProviderRequestForwardingUseCaseResult,
    ProviderRequestForwardingUseCaseSuccess,
)


class CreateResponsesCommand(ForwardingCommand[CreateResponsesBody]): ...


CreateResponsesUseCaseSuccess = ProviderRequestForwardingUseCaseSuccess


class CreateResponsesUseCase(ProviderRequestForwardingUseCase[CreateResponsesCommand, ProviderRequestForwardingUseCaseResult[Response]]):
    ROUTER_TYPE = RouterType.TEXT_GENERATION
    ENDPOINT = ProviderEndpoint.RESPONSES
