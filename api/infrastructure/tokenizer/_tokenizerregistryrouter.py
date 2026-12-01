from api.domain.model import ModelTokenizer
from api.domain.provider import TokenizerRegistry
from api.domain.provider.entities import Tokenizer
from api.domain.provider.errors import TokenizerNotLoadableError


class TokenizerRegistryRouter(TokenizerRegistry):
    """
    A name of the `Tokenizer` enum is served by the tiktoken registry, any other name is a Hugging Face Hub repository.
    """

    def __init__(self, tiktoken_registry: TokenizerRegistry, huggingface_registry: TokenizerRegistry):
        self.tiktoken_registry = tiktoken_registry
        self.huggingface_registry = huggingface_registry

    async def get(self, tokenizer_name: str, hf_token: str | None) -> ModelTokenizer | TokenizerNotLoadableError:
        if tokenizer_name in set(Tokenizer):
            return await self.tiktoken_registry.get(tokenizer_name=tokenizer_name, hf_token=hf_token)
        return await self.huggingface_registry.get(tokenizer_name=tokenizer_name, hf_token=hf_token)
