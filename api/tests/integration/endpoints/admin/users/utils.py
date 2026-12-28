from collections.abc import Callable

from fastapi import FastAPI
from openfga_sdk.client import OpenFgaClient
from openfga_sdk.models import ReadRequestTupleKey

from api.dependencies import _authorization_client
from api.domain.user.entities import PlatformAccess
from api.infrastructure.openfga import OpenFgaUserAuthorization


class FailingPlatformAccessChangeAuthorization(OpenFgaUserAuthorization):
    async def change_platform_access(self, user_id: int, access: PlatformAccess) -> None:
        raise ConnectionError("OpenFGA is unavailable")


def override_with_failing_platform_access_change(app: FastAPI) -> Callable[[], OpenFgaUserAuthorization]:
    return lambda: FailingPlatformAccessChangeAuthorization(openfga_client=app.dependency_overrides[_authorization_client]())


async def read_platform_relations(openfga_client: OpenFgaClient, user_id: int) -> set[str]:
    response = await openfga_client.read(ReadRequestTupleKey(user=f"user:{user_id}", object="platform:api"))

    return {relation_tuple.key.relation for relation_tuple in response.tuples}
