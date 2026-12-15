from api.domain.provider.entities import ProviderEndpoint
from api.domain.response.entities import CreateResponsesBody, Response
from api.domain.response.errors import UnsupportedResponsesParametersError
from api.domain.router.entities import RouterType
from api.use_cases._providerrequestforwardingusecase import (
    ForwardingCommand,
    ProviderRequestForwardingUseCase,
    ProviderRequestForwardingUseCaseResult,
    ProviderRequestForwardingUseCaseSuccess,
)


class CreateResponsesCommand(ForwardingCommand[CreateResponsesBody]): ...


CreateResponsesUseCaseSuccess = ProviderRequestForwardingUseCaseSuccess


class CreateResponsesUseCase(
    ProviderRequestForwardingUseCase[CreateResponsesCommand, ProviderRequestForwardingUseCaseResult[Response] | UnsupportedResponsesParametersError]
):
    ROUTER_TYPE = RouterType.TEXT_GENERATION
    ENDPOINT = ProviderEndpoint.RESPONSES

    def _check_command(self, command: CreateResponsesCommand) -> UnsupportedResponsesParametersError | None:
        if unsupported_parameters := command.payload.get_unsupported_parameters():
            return UnsupportedResponsesParametersError(params=unsupported_parameters)

        return None
