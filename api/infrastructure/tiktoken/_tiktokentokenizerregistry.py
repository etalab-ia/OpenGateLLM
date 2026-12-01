import asyncio

import requests
import tiktoken
from tiktoken import Encoding

from api.domain.model import ModelTokenizer
from api.domain.provider import TokenizerRegistry
from api.domain.provider.entities import Tokenizer
from api.domain.provider.errors import TokenizerNotLoadableError
from api.infrastructure.tiktoken._tiktokenmodeltokenizer import TiktokenModelTokenizer

UNKNOWN_TOKENIZER = "UnknownTokenizer"
TIKTOKEN_PREFIX = "tiktoken_"


def get_tiktoken_encoding(tokenizer: Tokenizer) -> Encoding:
    return tiktoken.get_encoding(tokenizer.value.removeprefix(TIKTOKEN_PREFIX))


class TiktokenTokenizerRegistry(TokenizerRegistry):
    """
    Serves the tiktoken tokenizers of the `Tokenizer` enum and keeps them in memory for the life of the process.

    It ignores the token. An encoding is downloaded the first time it is used and then read from the tiktoken cache, so
    a failed download comes back as a `TokenizerNotLoadableError` whose `detail` is the name of the exception class, like
    the Hugging Face registry. A name outside the enum gets `UnknownTokenizer`.
    """

    def __init__(self):
        self._tokenizers: dict[Tokenizer, ModelTokenizer] = {}

    async def get(self, tokenizer_name: str, hf_token: str | None) -> ModelTokenizer | TokenizerNotLoadableError:
        try:
            tokenizer = Tokenizer(tokenizer_name)
        except ValueError:
            return TokenizerNotLoadableError(tokenizer_name=tokenizer_name, detail=UNKNOWN_TOKENIZER)

        if tokenizer in self._tokenizers:
            return self._tokenizers[tokenizer]

        try:
            encoding = await asyncio.to_thread(get_tiktoken_encoding, tokenizer)
        except requests.RequestException as error:
            return TokenizerNotLoadableError(tokenizer_name=tokenizer_name, detail=type(error).__name__)

        self._tokenizers[tokenizer] = TiktokenModelTokenizer(model=encoding)
        return self._tokenizers[tokenizer]
