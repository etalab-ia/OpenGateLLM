from dataclasses import dataclass

from api.domain.audio.entities import AudioTranscriptions, AudioTranscriptionsResponseFormat, CreateAudioTranscriptionsForm
from api.domain.audio.errors import AudioFileSizeLimitExceededError
from api.domain.provider.entities import ProviderEndpoint
from api.domain.router.entities import RouterType
from api.use_cases.services import ForwardedResponse, ForwardingCommand, ProviderRequestForwarder, ProviderRequestForwardingError


class CreateAudioTranscriptionsCommand(ForwardingCommand[CreateAudioTranscriptionsForm]):
    @property
    def file_size(self) -> int:
        return self.payload.file.size

    @property
    def media_type(self) -> AudioTranscriptionsResponseFormat:
        return self.payload.response_format.media_type


@dataclass
class CreateAudioTranscriptionsJsonUseCaseSuccess:
    data: AudioTranscriptions
    headers: dict[str, str]
    media_type: str


@dataclass
class CreateAudioTranscriptionsTextUseCaseSuccess:
    text: str
    headers: dict[str, str]
    media_type: str


type AudioTranscriptionsUseCaseError = AudioFileSizeLimitExceededError | ProviderRequestForwardingError

type CreateAudioTranscriptionsUseCaseResult = (
    CreateAudioTranscriptionsJsonUseCaseSuccess | CreateAudioTranscriptionsTextUseCaseSuccess | AudioTranscriptionsUseCaseError
)


class CreateAudioTranscriptionsUseCase:
    def __init__(self, provider_request_forwarder: ProviderRequestForwarder, audio_file_size_limit: int | None = None) -> None:
        self.provider_request_forwarder = provider_request_forwarder
        self.audio_file_size_limit = audio_file_size_limit

    async def execute(self, command: CreateAudioTranscriptionsCommand) -> CreateAudioTranscriptionsUseCaseResult:
        if self.audio_file_size_limit is not None and command.file_size > self.audio_file_size_limit:
            return AudioFileSizeLimitExceededError(size=command.file_size, expected_size=self.audio_file_size_limit)

        result = await self.provider_request_forwarder.forward(
            command=command, router_type=RouterType.AUTOMATIC_SPEECH_RECOGNITION, endpoint=ProviderEndpoint.AUDIO_TRANSCRIPTIONS
        )
        match result:
            case ForwardedResponse(response=response, headers=headers) if response.data:
                return CreateAudioTranscriptionsJsonUseCaseSuccess(data=response.data, headers=headers, media_type=command.media_type)
            case ForwardedResponse(response=response, headers=headers):
                return CreateAudioTranscriptionsTextUseCaseSuccess(text=response.text, headers=headers, media_type=command.media_type)
            case error:
                return error
