from api.domain.provider.entities import ProviderResponse
from api.domain.response.entities import CreateResponsesBody, Response
from api.tests.integration.factories.vllm import VllmResponsesResponseFactory

MODEL_NAME = "responses-router"


def _body(**fields) -> CreateResponsesBody:
    return CreateResponsesBody(model=MODEL_NAME, input=fields.pop("input", "hello"), **fields)


def _message(*parts: dict) -> dict:
    return {"id": "msg_1", "type": "message", "role": "assistant", "status": "completed", "content": list(parts)}


def _reasoning(*texts: str) -> dict:
    return {"id": "rs_1", "type": "reasoning", "summary": [], "content": [{"type": "reasoning_text", "text": text} for text in texts]}


def _response(output: list[dict], **fields) -> Response:
    return Response(**VllmResponsesResponseFactory(output=output, **fields))


class TestCreateResponsesBodyPrompts:
    def test_should_return_the_text_input_when_input_is_a_string(self):
        # Act
        prompts = _body(input="hello").get_prompts()

        # Assert
        assert prompts == ["hello"]

    def test_should_return_the_text_of_every_message_and_part_when_input_is_a_list(self):
        # Arrange
        body = _body(
            input=[
                {"role": "user", "content": "hello"},
                {"role": "user", "content": [{"type": "input_text", "text": "world"}, {"type": "input_text", "text": "!"}]},
            ]
        )

        # Act
        prompts = body.get_prompts()

        # Assert
        assert prompts == ["hello", "world", "!"]

    def test_should_skip_what_has_no_text(self):
        # Arrange
        body = _body(
            input=[
                {"type": "function_call_output", "call_id": "1", "output": "x"},
                {"role": "user", "content": [{"type": "input_image", "image_url": "https://x.test/a.png"}, {"text": "hello"}]},
            ]
        )

        # Act
        prompts = body.get_prompts()

        # Assert
        assert prompts == ["hello"]

    def test_should_put_the_instructions_first_when_provided(self):
        # Act
        prompts = _body(input="hello", instructions="be brief").get_prompts()

        # Assert
        assert prompts == ["be brief", "hello"]


class TestResponseUsage:
    def test_should_convert_the_provider_usage_to_the_gateway_usage(self):
        # Arrange
        usage = {"input_tokens": 12, "output_tokens": 4, "total_tokens": 16, "input_tokens_details": {"cached_tokens": 2}}

        # Act
        response = _response([_message()], usage=usage)

        # Assert
        assert response.usage.prompt_tokens == 12
        assert response.usage.completion_tokens == 4
        assert response.usage.total_tokens == 16
        assert response.usage.prompt_tokens_details.cached_tokens == 2

    def test_should_compute_the_total_tokens_when_the_provider_does_not_send_it(self):
        # Act
        response = _response([_message()], usage={"input_tokens": 12, "output_tokens": 4})

        # Assert
        assert response.usage.total_tokens == 16

    def test_should_keep_the_usage_when_it_is_already_a_gateway_usage(self):
        # Act
        response = _response([_message()], usage={"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5})

        # Assert
        assert response.usage.prompt_tokens == 3
        assert response.usage.completion_tokens == 2

    def test_should_report_no_usage_when_the_provider_sends_none(self):
        # Arrange: the gateway then bills on its own token estimation
        data = VllmResponsesResponseFactory()
        del data["usage"]

        # Act
        usage = ProviderResponse(data=Response(**data)).get_usage()

        # Assert
        assert usage is None


class TestResponseCompletions:
    def test_should_return_the_reasoning_then_the_text_of_the_message(self):
        # Arrange
        response = _response([_reasoning("thinking"), _message({"type": "output_text", "text": "hi", "annotations": []})])

        # Act
        completions = response.get_completions()

        # Assert
        assert completions == ["thinking", "hi"]

    def test_should_return_the_refusal_of_the_message(self):
        # Arrange
        response = _response([_message({"type": "refusal", "refusal": "no"})])

        # Act
        completions = response.get_completions()

        # Assert
        assert completions == ["no"]

    def test_should_return_nothing_when_the_reasoning_has_no_content(self):
        # Arrange
        response = _response([{"id": "rs_1", "type": "reasoning", "summary": []}])

        # Act
        completions = response.get_completions()

        # Assert
        assert completions == []
