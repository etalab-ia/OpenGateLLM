from api.domain.provider import ProviderAuthorization
from api.domain.router import RouterAuthorization


class OpenFgaProviderAuthorization(ProviderAuthorization):
    # a provider has no permission of its own: the permissions of its router answer
    def __init__(self, router_authorization: RouterAuthorization):
        self.router_authorization = router_authorization

    async def can_read_provider(self, user_id: int) -> bool:
        return await self.router_authorization.can_read_router(user_id=user_id)

    async def can_update_provider(self, user_id: int, router_id: int) -> bool:
        return await self.router_authorization.can_update_router(user_id=user_id, router_id=router_id)
