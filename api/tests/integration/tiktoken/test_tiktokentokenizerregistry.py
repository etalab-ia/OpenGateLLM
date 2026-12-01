import pytest

from api.domain.provider.errors import TokenizerNotLoadableError
from api.infrastructure.tiktoken import TiktokenModelTokenizer, TiktokenTokenizerRegistry


@pytest.mark.asyncio(loop_scope="session")
async def test_should_return_the_same_tokenizer_when_the_name_is_in_the_enum():
    # Arrange
    registry = TiktokenTokenizerRegistry()

    # Act
    first = await registry.get("tiktoken_gpt2", hf_token=None)
    second = await registry.get("tiktoken_gpt2", hf_token="ignored")

    # Assert
    assert isinstance(first, TiktokenModelTokenizer)
    assert second is first


@pytest.mark.asyncio(loop_scope="session")
async def test_should_return_an_error_when_the_name_is_not_in_the_enum():
    # Act
    result = await TiktokenTokenizerRegistry().get("org/model", hf_token=None)

    # Assert
    assert result == TokenizerNotLoadableError(tokenizer_name="org/model", detail="UnknownTokenizer")
