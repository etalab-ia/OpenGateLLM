from dataclasses import dataclass

from api.domain.ocr.entities import OCR, CreateOCRBody
from api.domain.provider.entities import ProviderEndpoint
from api.domain.router.entities import RouterType
from api.use_cases.services import ForwardedResponse, ForwardingCommand, ProviderRequestForwarder, ProviderRequestForwardingError


class CreateOCRCommand(ForwardingCommand[CreateOCRBody]): ...


@dataclass
class CreateOCRUseCaseSuccess:
    data: OCR
    headers: dict[str, str]


type CreateOCRUseCaseResult = CreateOCRUseCaseSuccess | ProviderRequestForwardingError


class CreateOCRUseCase:
    def __init__(self, provider_request_forwarder: ProviderRequestForwarder) -> None:
        self.provider_request_forwarder = provider_request_forwarder

    async def execute(self, command: CreateOCRCommand) -> CreateOCRUseCaseResult:
        result = await self.provider_request_forwarder.forward(command=command, router_type=RouterType.IMAGE_TO_TEXT, endpoint=ProviderEndpoint.OCR)
        match result:
            case ForwardedResponse() as forwarded_response:
                return CreateOCRUseCaseSuccess(data=forwarded_response.response.data, headers=forwarded_response.headers)
            case error:
                return error
