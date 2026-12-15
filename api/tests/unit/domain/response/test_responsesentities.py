from api.domain.chat.entities import ChatCompletion
from api.domain.usage.entities import Usage

MODEL_NAME = "chat-router"


def _completion(content: str | None = "hi there", finish_reason: str = "stop", **message_fields) -> ChatCompletion:
    return ChatCompletion(
        id="chat-1",
        model=MODEL_NAME,
        object="chat.completion",
        created=1700000000,
        choices=[{"index": 0, "finish_reason": finish_reason, "message": {"role": "assistant", "content": content, **message_fields}}],
        usage=Usage(prompt_tokens=3, completion_tokens=2, total_tokens=5),
    )
