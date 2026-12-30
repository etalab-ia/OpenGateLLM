from api.domain.authorization.entities import AuthorizationObject, PlatformRelation
from api.domain.key import KeyAuthorization
from api.infrastructure.openfga._openfgaauthorizationclient import OpenFgaAuthorizationClient


class OpenFgaKeyAuthorization(KeyAuthorization):
    def __init__(self, openfga_client: OpenFgaAuthorizationClient):
        self.openfga_client = openfga_client

    async def can_create_key(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_CREATE_KEY, object=platform_object)

    async def can_read_keys(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_READ_KEY, object=platform_object)

    async def can_read_key(self, user_id: int, key_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_READ_KEY, object=platform_object)

    async def can_delete_key(self, user_id: int, key_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_DELETE_KEY, object=platform_object)
