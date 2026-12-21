from pydantic import BaseModel

from api.domain import ForwardablePayload
from api.domain.key.entities import Key
from api.domain.user.views import AuthenticatedUserView


class ForwardingCommand[TPayload: ForwardablePayload](BaseModel):
    payload: TPayload
    authenticated_user: AuthenticatedUserView
    authenticated_key: Key

    @property
    def model(self) -> str | None:
        return self.payload.model

    def get_prompts(self) -> list[str]:
        return self.payload.get_prompts()


class StreamForwardingCommand[TPayload: ForwardablePayload](ForwardingCommand[TPayload]):
    @property
    def stream(self) -> bool:
        return self.payload.stream
