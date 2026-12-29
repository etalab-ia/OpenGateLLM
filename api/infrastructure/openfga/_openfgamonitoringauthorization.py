from api.domain.authorization.entities import AuthorizationObject, PlatformRelation
from api.domain.monitoring import MonitoringAuthorization
from api.infrastructure.openfga._openfgaauthorizationclient import OpenFgaAuthorizationClient


class OpenFgaMonitoringAuthorization(MonitoringAuthorization):
    def __init__(self, openfga_client: OpenFgaAuthorizationClient):
        self.openfga_client = openfga_client

    async def can_read_metrics(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_READ_METRICS, object=platform_object)
