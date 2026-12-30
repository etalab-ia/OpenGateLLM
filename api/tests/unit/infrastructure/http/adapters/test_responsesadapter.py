from http import HTTPMethod

import pytest

from api.domain.provider.entities import ProviderResponse, ProviderType
from api.domain.provider.errors import ProviderAdapterValidationResponseError
from api.domain.response.entities import CreateResponsesBody, Response
from api.infrastructure.http import HttpProviderResponse
from api.infrastructure.http.adapters.responses import ResponsesAdapter
from api.infrastructure.http.adapters.responses.edenai import EdenaiResponsesAdapter
from api.tests.integration.factories.vllm import VllmResponsesResponseFactory
from api.tests.unit.infrastructure.factories import ProviderRequestFactory
from api.tests.unit.use_case.factories import ProviderFactory


@pytest.fixture
def responses_adapter() -> ResponsesAdapter:
    return ResponsesAdapter(provider=ProviderFactory(type=ProviderType.VLLM, url="https://vllm.test", model_name="test-vllm-model"))


class TestResponsesAdapter:
    def test_should_post_to_the_provider_responses_route(self, responses_adapter):
        # Act
        result = responses_adapter.to_http_request(ProviderRequestFactory(responses=True))

        # Assert
        assert result.method == HTTPMethod.POST
        assert result.url == "https://vllm.test/v1/responses"

    def test_should_replace_the_model_by_the_provider_model_name_and_forward_the_other_parameters(self, responses_adapter):
        # Arrange
        request = ProviderRequestFactory(responses=True)
        request.payload = CreateResponsesBody(
            model="openweight-chat",
            input=[{"role": "user", "content": [{"type": "input_text", "text": "hello"}]}],
            instructions="be brief",
            max_output_tokens=50,
            reasoning={"effort": "low"},
        )

        # Act
        result = responses_adapter.to_http_request(request)

        # Assert
        assert result.body["model"] == "test-vllm-model"
        assert result.body["input"] == [{"role": "user", "content": [{"type": "input_text", "text": "hello"}]}]
        assert result.body["instructions"] == "be brief"
        assert result.body["max_output_tokens"] == 50
        assert result.body["reasoning"] == {"effort": "low"}

    def test_should_ask_the_provider_not_to_store_the_response(self, responses_adapter):
        # Arrange
        request = ProviderRequestFactory(responses=True)
        request.payload.store = True

        # Act
        result = responses_adapter.to_http_request(request)

        # Assert
        assert result.body["store"] is False

    def test_should_forward_the_stream_flag_to_the_provider(self, responses_adapter):
        # Arrange
        request = ProviderRequestFactory(responses=True)
        request.payload.stream = True

        # Act
        result = responses_adapter.to_http_request(request)

        # Assert
        assert result.body["stream"] is True

    def test_should_return_the_response_with_the_requested_model_and_request_id(self, responses_adapter):
        # Arrange
        request = ProviderRequestFactory(responses=True)
        http_response = HttpProviderResponse(status_code=200, data=VllmResponsesResponseFactory(), headers={})

        # Act
        result = responses_adapter.to_provider_response(http_response=http_response, request=request)

        # Assert
        assert isinstance(result, ProviderResponse)
        assert isinstance(result.data, Response)
        assert result.data.id == request.id
        assert result.data.model == request.payload.model

    def test_should_return_a_validation_error_when_the_provider_response_is_malformed(self, responses_adapter):
        # Arrange
        http_response = HttpProviderResponse(status_code=200, data={"object": "response"}, headers={})

        # Act
        result = responses_adapter.to_provider_response(http_response=http_response, request=ProviderRequestFactory(responses=True))

        # Assert
        assert isinstance(result, ProviderAdapterValidationResponseError)


class TestEdenaiResponsesAdapter:
    def test_should_post_to_the_edenai_v3_route(self):
        # Arrange
        adapter = EdenaiResponsesAdapter(provider=ProviderFactory(type=ProviderType.EDENAI, url="https://edenai.test", model_name="test-edenai-model"))  # fmt: off

        # Act
        result = adapter.to_http_request(ProviderRequestFactory(responses=True))

        # Assert
        assert result.url == "https://edenai.test/v3/responses"
        assert result.body["model"] == "test-edenai-model"
