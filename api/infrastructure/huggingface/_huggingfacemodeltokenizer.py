from tokenizers import CompiledTokenizer

from api.domain.model import ModelTokenizer
from api.domain.model.errors import TextNotTokenizableError


class HuggingFaceModelTokenizer(ModelTokenizer):
    def __init__(self, model: CompiledTokenizer):
        self.model = model

    def compute_tokens(self, texts: list[str]) -> int | TextNotTokenizableError:
        if not texts:
            return 0

        return len(self.model.encode(" ".join(texts).strip(), add_special_tokens=False).ids)
