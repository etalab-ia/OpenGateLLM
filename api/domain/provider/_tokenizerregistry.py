from abc import ABC, abstractmethod

from api.domain.model import ModelTokenizer
from api.domain.provider.errors import TokenizerNotLoadableError


class TokenizerRegistry(ABC):
    @abstractmethod
    async def get(self, tokenizer_name: str, hf_token: str | None) -> ModelTokenizer | TokenizerNotLoadableError:
        pass
