from api.domain.usage.entities import EnvironmentalImpacts, PromptTokensDetails, Usage
from api.infrastructure.fastapi.schemas.responses import ResponsesUsage


def _usage(**overrides) -> Usage:
    fields = {"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5, "cost": 0.1, "impacts": EnvironmentalImpacts(kWh=1.0, kgCO2eq=2.0)}
    fields.update(overrides)
    return Usage(**fields)


class TestResponsesUsage:
    def test_should_expose_the_openai_token_fields_from_the_opengatellm_usage(self):
        # Act
        usage = ResponsesUsage.model_validate(_usage())

        # Assert
        assert usage.input_tokens == 3
        assert usage.output_tokens == 2
        assert usage.total_tokens == 5

    def test_should_keep_the_opengatellm_fields_next_to_the_openai_ones(self):
        # Act
        usage = ResponsesUsage.model_validate(_usage())

        # Assert
        assert usage.prompt_tokens == 3
        assert usage.completion_tokens == 2
        assert usage.cost == 0.1
        assert usage.impacts.kWh == 1.0
        assert usage.impacts.kgCO2eq == 2.0

    def test_should_report_the_cached_prompt_tokens_as_cached_input_tokens(self):
        # Act
        usage = ResponsesUsage.model_validate(_usage(prompt_tokens_details=PromptTokensDetails(cached_tokens=7)))

        # Assert
        assert usage.input_tokens_details.cached_tokens == 7

    def test_should_report_no_reasoning_tokens(self):
        # Act
        usage = ResponsesUsage.model_validate(_usage())

        # Assert
        assert usage.output_tokens_details.reasoning_tokens == 0

    def test_should_default_to_an_empty_usage(self):
        # Act
        usage = ResponsesUsage.model_validate(Usage())

        # Assert
        assert usage.input_tokens == 0
        assert usage.output_tokens == 0
        assert usage.cost == 0.0
