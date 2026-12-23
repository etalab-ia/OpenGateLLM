from unittest.mock import create_autospec

import pytest

from api.domain.audio.entities import (
    AudioTranscriptions,
    AudioTranscriptionsResponseFormat,
    CreateAudioTranscriptionsFile,
    CreateAudioTranscriptionsForm,
)
from api.domain.audio.errors import AudioFileSizeLimitExceededError
from api.domain.model.errors import TooBusyModelError
from api.domain.provider.entities import ProviderEndpoint, ProviderResponse
from api.domain.router.entities import RouterType
from api.tests.unit.use_case.factories import AuthenticatedUserFactory, KeyFactory
from api.use_cases.audio import (
    CreateAudioTranscriptionsCommand,
    CreateAudioTranscriptionsJsonUseCaseSuccess,
    CreateAudioTranscriptionsTextUseCaseSuccess,
    CreateAudioTranscriptionsUseCase,
)
from api.use_cases.services import ForwardedResponse, ProviderRequestForwarder

HEADERS = {"x-ratelimit-remaining-requests": "99"}


@pytest.fixture
def sample_transcriptions():
    return AudioTranscriptions(id="audio-1", text="hello world", model="audio-router")


@pytest.fixture
def admin_user():
    return AuthenticatedUserFactory(id=1, admin=True)


@pytest.fixture
def make_command():
    def _make(
        user,
        *,
        size: int = 10,
        response_format: AudioTranscriptionsResponseFormat = AudioTranscriptionsResponseFormat.JSON,
    ):
        return CreateAudioTranscriptionsCommand(
            payload=CreateAudioTranscriptionsForm(
                file=CreateAudioTranscriptionsFile(
                    name="speech.mp3",
                    file=b"audio-bytes",
                    content_type="audio/mpeg",
                    size=size,
                ),
                model="audio-router",
                language=None,
                prompt="transcribe this",
                response_format=response_format,
                temperature=0.0,
            ),
            authenticated_user=user,
            authenticated_key=KeyFactory(),
        )

    return _make


@pytest.fixture
def mock_provider_request_forwarder(sample_transcriptions):
    provider_request_forwarder = create_autospec(ProviderRequestForwarder, instance=True, spec_set=True)
    provider_request_forwarder.forward.return_value = ForwardedResponse(response=ProviderResponse(data=sample_transcriptions), headers=HEADERS)
    return provider_request_forwarder


@pytest.fixture
def use_case(mock_provider_request_forwarder) -> CreateAudioTranscriptionsUseCase:
    return CreateAudioTranscriptionsUseCase(provider_request_forwarder=mock_provider_request_forwarder, audio_file_size_limit=None)


class TestCreateAudioTranscriptionsUseCaseExecute:
    @pytest.mark.asyncio
    async def test_should_return_file_size_limit_exceeded_error_without_forwarding_when_the_file_is_too_large(
        self, make_command, admin_user, mock_provider_request_forwarder
    ):
        # Arrange
        use_case = CreateAudioTranscriptionsUseCase(provider_request_forwarder=mock_provider_request_forwarder, audio_file_size_limit=5)
        command = make_command(admin_user, size=10)

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert result == AudioFileSizeLimitExceededError(size=10, expected_size=5)
        mock_provider_request_forwarder.forward.assert_not_awaited()

    @pytest.mark.asyncio
    async def test_should_forward_the_file_when_its_size_equals_the_limit(self, make_command, admin_user, mock_provider_request_forwarder):
        # Arrange
        use_case = CreateAudioTranscriptionsUseCase(provider_request_forwarder=mock_provider_request_forwarder, audio_file_size_limit=10)
        command = make_command(admin_user, size=10)

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert isinstance(result, CreateAudioTranscriptionsJsonUseCaseSuccess)
        mock_provider_request_forwarder.forward.assert_awaited_once()

    @pytest.mark.asyncio
    async def test_should_return_json_success_when_the_response_has_data(
        self, use_case, make_command, admin_user, sample_transcriptions, mock_provider_request_forwarder
    ):
        # Arrange
        command = make_command(admin_user)

        # Act
        result = await use_case.execute(command=command)

        # Assert
        mock_provider_request_forwarder.forward.assert_awaited_once_with(
            command=command, router_type=RouterType.AUTOMATIC_SPEECH_RECOGNITION, endpoint=ProviderEndpoint.AUDIO_TRANSCRIPTIONS
        )
        assert isinstance(result, CreateAudioTranscriptionsJsonUseCaseSuccess)
        assert result.data is sample_transcriptions
        assert result.headers == HEADERS
        assert result.media_type == "application/json"

    @pytest.mark.asyncio
    async def test_should_return_text_success_when_the_response_has_no_data(
        self, use_case, make_command, admin_user, mock_provider_request_forwarder
    ):
        # Arrange
        command = make_command(admin_user, response_format=AudioTranscriptionsResponseFormat.TEXT)
        mock_provider_request_forwarder.forward.return_value = ForwardedResponse(response=ProviderResponse(text="hello world"), headers=HEADERS)

        # Act
        result = await use_case.execute(command=command)

        # Assert
        assert isinstance(result, CreateAudioTranscriptionsTextUseCaseSuccess)
        assert result.text == "hello world"
        assert result.headers == HEADERS
        assert result.media_type == "text/plain"

    @pytest.mark.asyncio
    async def test_should_return_the_forwarding_error_when_the_request_fails(
        self, use_case, make_command, admin_user, mock_provider_request_forwarder
    ):
        # Arrange
        error = TooBusyModelError(status_code=503, detail="busy")
        mock_provider_request_forwarder.forward.return_value = error

        # Act
        result = await use_case.execute(command=make_command(admin_user))

        # Assert
        assert result is error
