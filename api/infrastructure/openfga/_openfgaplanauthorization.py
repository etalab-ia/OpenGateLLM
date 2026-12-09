from api.domain.authorization.entities import AuthorizationObject, PlatformRelation
from api.domain.plan import PlanAuthorization
from api.infrastructure.openfga._openfgaauthorizationclient import OpenFgaAuthorizationClient


class OpenFgaPlanAuthorization(PlanAuthorization):
    def __init__(self, openfga_client: OpenFgaAuthorizationClient):
        self.openfga_client = openfga_client

    async def can_create_plan(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_CREATE_PLAN, object=platform_object)

    async def can_read_plans(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_READ_PLAN, object=platform_object)

    async def can_read_plan(self, user_id: int, plan_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_READ_PLAN, object=platform_object)

    async def can_update_plan(self, user_id: int, plan_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_UPDATE_PLAN, object=platform_object)

    async def can_delete_plan(self, user_id: int, plan_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_DELETE_PLAN, object=platform_object)
