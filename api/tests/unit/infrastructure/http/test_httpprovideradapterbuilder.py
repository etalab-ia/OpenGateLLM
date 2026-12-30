import pytest

from api.domain.provider.entities import ProviderEndpoint, ProviderType
from api.domain.provider.errors import UnsupportedProviderEndpointError
from api.infrastructure.http import HttpProviderAdapterBuilder
from api.infrastructure.http.adapters.audio import AudioTranscriptionsAdapter
from api.infrastructure.http.adapters.audio.mistral import MistralAudioTranscriptionsAdapter
from api.infrastructure.http.adapters.chat import ChatCompletionsAdapter
from api.infrastructure.http.adapters.chat.edenai import EdenaiChatCompletionsAdapter
from api.infrastructure.http.adapters.chat.mistral import MistralChatCompletionsAdapter
from api.infrastructure.http.adapters.embeddings import EmbeddingsAdapter
from api.infrastructure.http.adapters.models import ModelsAdapter
from api.infrastructure.http.adapters.models.edenai import EdenaiModelsAdapter
from api.infrastructure.http.adapters.models.mistral import MistralModelsAdapter
from api.infrastructure.http.adapters.models.tei import TeiModelsAdapter
from api.infrastructure.http.adapters.models.vllm import VllmModelsAdapter
from api.infrastructure.http.adapters.ocr import OcrAdapter
from api.infrastructure.http.adapters.rerank import RerankAdapter
from api.infrastructure.http.adapters.rerank.tei import TeiRerankAdapter
from api.infrastructure.http.adapters.rerank.vllm import VllmRerankAdapter
from api.infrastructure.http.adapters.responses import ResponsesAdapter
from api.infrastructure.http.adapters.responses.edenai import EdenaiResponsesAdapter
from api.tests.unit.use_case.factories import ProviderFactory


@pytest.fixture
def http_provider_adapter_builder() -> HttpProviderAdapterBuilder:
    return HttpProviderAdapterBuilder()


class TestHttpProviderAdapterBuilder:
    def test_should_pass_provider_to_adapter(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.VLLM, url="https://vllm.test")

        # Act
        result = http_provider_adapter_builder.build(endpoint=ProviderEndpoint.RERANK, provider=provider)

        # Assert
        assert isinstance(result, VllmRerankAdapter)
        assert result.provider == provider

    def test_should_return_default_audio_transcriptions_adapter_for_albert_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.ALBERT, url="https://albert.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.AUDIO_TRANSCRIPTIONS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, AudioTranscriptionsAdapter)

    def test_should_return_default_chat_completions_adapter_for_albert_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.ALBERT, url="https://albert.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.CHAT_COMPLETIONS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, ChatCompletionsAdapter)

    def test_should_return_default_embeddings_adapter_for_albert_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.ALBERT, url="https://albert.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.EMBEDDINGS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, EmbeddingsAdapter)

    def test_should_return_default_models_adapter_for_albert_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.ALBERT, url="https://albert.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.MODELS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, ModelsAdapter)

    def test_should_return_default_ocr_adapter_for_albert_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.ALBERT, url="https://albert.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.OCR,
            provider=provider,
        )

        # Assert
        assert isinstance(result, OcrAdapter)

    def test_should_return_default_rerank_adapter_for_albert_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.ALBERT, url="https://albert.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.RERANK,
            provider=provider,
        )

        # Assert
        assert isinstance(result, RerankAdapter)

    def test_should_return_mistral_audio_transcriptions_adapter_for_mistral_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.MISTRAL, url="https://mistral.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.AUDIO_TRANSCRIPTIONS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, MistralAudioTranscriptionsAdapter)

    def test_should_return_mistral_chat_completions_adapter_for_mistral_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.MISTRAL, url="https://mistral.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.CHAT_COMPLETIONS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, MistralChatCompletionsAdapter)

    def test_should_return_mistral_models_adapter_for_mistral_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.MISTRAL, url="https://mistral.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.MODELS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, MistralModelsAdapter)

    def test_should_return_mistral_embeddings_adapter_for_mistral_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.MISTRAL, url="https://mistral.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.EMBEDDINGS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, EmbeddingsAdapter)

    def test_should_return_mistral_ocr_adapter_for_mistral_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.MISTRAL, url="https://mistral.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.OCR,
            provider=provider,
        )

        # Assert
        assert isinstance(result, OcrAdapter)

    def test_should_return_openai_audio_transcriptions_adapter_for_openai_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.OPENAI, url="https://openai.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.AUDIO_TRANSCRIPTIONS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, AudioTranscriptionsAdapter)

    def test_should_return_openai_chat_completions_adapter_for_openai_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.OPENAI, url="https://openai.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.CHAT_COMPLETIONS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, ChatCompletionsAdapter)

    def test_should_return_openai_embeddings_adapter_for_openai_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.OPENAI, url="https://openai.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.EMBEDDINGS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, EmbeddingsAdapter)

    def test_should_return_openai_models_adapter_for_openai_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.OPENAI, url="https://openai.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.MODELS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, ModelsAdapter)

    def test_should_return_tei_models_adapter_for_tei_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.TEI, url="https://tei.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.MODELS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, TeiModelsAdapter)

    def test_should_return_tei_rerank_adapter_for_tei_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.TEI, url="https://tei.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.RERANK,
            provider=provider,
        )

        # Assert
        assert isinstance(result, TeiRerankAdapter)

    def test_should_return_tei_embeddings_adapter_for_tei_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.TEI, url="https://tei.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.EMBEDDINGS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, EmbeddingsAdapter)

    def test_should_return_vllm_models_adapter_for_vllm_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.VLLM, url="https://vllm.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.MODELS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, VllmModelsAdapter)

    def test_should_return_vllm_rerank_adapter_for_vllm_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.VLLM, url="https://vllm.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.RERANK,
            provider=provider,
        )

        # Assert
        assert isinstance(result, VllmRerankAdapter)

    def test_should_return_vllm_chat_completions_adapter_for_vllm_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.VLLM, url="https://vllm.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.CHAT_COMPLETIONS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, ChatCompletionsAdapter)

    def test_should_return_vllm_embeddings_adapter_for_vllm_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.VLLM, url="https://vllm.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.EMBEDDINGS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, EmbeddingsAdapter)

    def test_should_return_edenai_chat_completions_adapter_for_edenai_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.EDENAI, url="https://edenai.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.CHAT_COMPLETIONS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, EdenaiChatCompletionsAdapter)

    def test_should_return_edenai_models_adapter_for_edenai_provider(self, http_provider_adapter_builder: HttpProviderAdapterBuilder):
        # Arrange
        provider = ProviderFactory(type=ProviderType.EDENAI, url="https://edenai.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=ProviderEndpoint.MODELS,
            provider=provider,
        )

        # Assert
        assert isinstance(result, EdenaiModelsAdapter)

    @pytest.mark.parametrize(
        "provider_type,adapter_class",
        [
            (ProviderType.OPENAI, ResponsesAdapter),
            (ProviderType.VLLM, ResponsesAdapter),
            (ProviderType.ALBERT, ResponsesAdapter),
            (ProviderType.EDENAI, EdenaiResponsesAdapter),
        ],
    )
    def test_should_return_responses_adapter_for_providers_serving_the_responses_api(
        self, http_provider_adapter_builder: HttpProviderAdapterBuilder, provider_type: ProviderType, adapter_class: type
    ):
        # Arrange
        provider = ProviderFactory(type=provider_type, url="https://provider.test")

        # Act
        result = http_provider_adapter_builder.build(endpoint=ProviderEndpoint.RESPONSES, provider=provider)

        # Assert
        assert isinstance(result, adapter_class)

    @pytest.mark.parametrize(
        "provider_type,endpoint",
        [
            (ProviderType.TEI, ProviderEndpoint.RESPONSES),
            (ProviderType.EDENAI, ProviderEndpoint.AUDIO_TRANSCRIPTIONS),
            (ProviderType.EDENAI, ProviderEndpoint.EMBEDDINGS),
            (ProviderType.EDENAI, ProviderEndpoint.OCR),
            (ProviderType.EDENAI, ProviderEndpoint.RERANK),
            (ProviderType.MISTRAL, ProviderEndpoint.RERANK),
            (ProviderType.MISTRAL, ProviderEndpoint.RESPONSES),
            (ProviderType.OPENAI, ProviderEndpoint.OCR),
            (ProviderType.OPENAI, ProviderEndpoint.RERANK),
            (ProviderType.TEI, ProviderEndpoint.AUDIO_TRANSCRIPTIONS),
            (ProviderType.TEI, ProviderEndpoint.CHAT_COMPLETIONS),
            (ProviderType.TEI, ProviderEndpoint.OCR),
            (ProviderType.VLLM, ProviderEndpoint.OCR),
        ],
    )
    def test_should_return_unsupported_provider_endpoint_error_when_adapter_is_not_found(
        self,
        http_provider_adapter_builder: HttpProviderAdapterBuilder,
        provider_type: ProviderType,
        endpoint: ProviderEndpoint,
    ):
        # Arrange
        provider = ProviderFactory(type=provider_type, url="https://provider.test")

        # Act
        result = http_provider_adapter_builder.build(
            endpoint=endpoint,
            provider=provider,
        )

        # Assert
        assert isinstance(result, UnsupportedProviderEndpointError)
        assert result.endpoint == endpoint
        assert result.provider_type == provider_type
