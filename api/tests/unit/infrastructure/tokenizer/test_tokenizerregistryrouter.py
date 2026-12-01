from unittest.mock import create_autospec

import pytest

from api.domain.provider import TokenizerRegistry
from api.infrastructure.tokenizer import TokenizerRegistryRouter


@pytest.fixture
def mock_tiktoken_registry():
    return create_autospec(TokenizerRegistry, instance=True, spec_set=True)


@pytest.fixture
def mock_huggingface_registry():
    return create_autospec(TokenizerRegistry, instance=True, spec_set=True)


@pytest.mark.asyncio
async def test_should_use_the_tiktoken_registry_when_the_name_is_in_the_enum(mock_tiktoken_registry, mock_huggingface_registry):
    # Arrange
    router = TokenizerRegistryRouter(tiktoken_registry=mock_tiktoken_registry, huggingface_registry=mock_huggingface_registry)

    # Act
    result = await router.get("tiktoken_gpt2", hf_token=None)

    # Assert
    assert result is mock_tiktoken_registry.get.return_value
    mock_tiktoken_registry.get.assert_awaited_once_with(tokenizer_name="tiktoken_gpt2", hf_token=None)
    mock_huggingface_registry.get.assert_not_awaited()


@pytest.mark.asyncio
async def test_should_use_the_huggingface_registry_when_the_name_is_not_in_the_enum(mock_tiktoken_registry, mock_huggingface_registry):
    # Arrange
    router = TokenizerRegistryRouter(tiktoken_registry=mock_tiktoken_registry, huggingface_registry=mock_huggingface_registry)

    # Act
    result = await router.get("org/model", hf_token="hf_x")

    # Assert
    assert result is mock_huggingface_registry.get.return_value
    mock_huggingface_registry.get.assert_awaited_once_with(tokenizer_name="org/model", hf_token="hf_x")
    mock_tiktoken_registry.get.assert_not_awaited()
