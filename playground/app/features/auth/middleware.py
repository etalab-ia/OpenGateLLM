import reflex as rx
from reflex.middleware import Middleware

from app.features.auth.state import AuthState


class SsoSessionMiddleware(Middleware):
    """Serve an authenticated state only to the oauth2-proxy user who logged it in.

    The Reflex session token travels in the websocket URL (`/_event/?token=...`) and can leak through proxy logs.
    The identity headers, set by nginx from the oauth2-proxy session on the websocket handshake, cannot be replayed
    with the token: an event whose connection belongs to another SSO user, or to none, finds a logged-out state.
    """

    async def preprocess(self, app, state: rx.State, event):
        auth_state = await state.get_state(AuthState)
        if not auth_state.is_authenticated:
            return None
        if auth_state._sso_identity == AuthState._sso_identity_from_headers(headers=state.router.headers.raw_headers):
            return None

        # With redis, substates not needed by this event are not loaded, and reset() only clears loaded ones.
        await self._load_substates(state=state, state_class=AuthState)
        auth_state.reset()
        return None

    @staticmethod
    async def _load_substates(state: rx.State, state_class: type[rx.State]) -> None:
        for substate_class in state_class.get_substates():
            await state.get_state(substate_class)
            await SsoSessionMiddleware._load_substates(state=state, state_class=substate_class)
