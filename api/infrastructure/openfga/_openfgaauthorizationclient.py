from typing import Any

from openfga_sdk.client import OpenFgaClient
from openfga_sdk.client.models import (
    ClientCheckRequest,
    ClientTuple,
    ClientWriteRequest,
    ClientWriteRequestOnDuplicateWrites,
    ClientWriteRequestOnMissingDeletes,
    ConflictOptions,
)
from openfga_sdk.models import ReadRequestTupleKey, TupleKey

from api.domain.authorization import AuthorizationClient
from api.domain.authorization.entities import (
    AuthorizationObject,
    AuthorizationObjectType,
    AuthorizationRelation,
    OrganizationRelation,
    PlatformRelation,
    ProjectRelation,
    RelationTuple,
)


class OpenFgaAuthorizationClient(AuthorizationClient):
    MAX_TUPLES_PER_WRITE = 100  # OpenFGA's default OPENFGA_MAX_TUPLES_PER_WRITE, shared by the writes and the deletes of one request
    READ_PAGE_SIZE = 100  # the largest page OpenFGA serves
    RELATIONS_BY_OBJECT_TYPE = {
        AuthorizationObjectType.PLATFORM: PlatformRelation,
        AuthorizationObjectType.ORGANIZATION: OrganizationRelation,
        AuthorizationObjectType.PROJECT: ProjectRelation,
    }

    def __init__(self, client: OpenFgaClient):
        self.client = client

    async def check(self, subject: AuthorizationObject, relation: AuthorizationRelation, object: AuthorizationObject) -> bool:
        request = ClientCheckRequest(user=str(subject), relation=str(relation), object=str(object))
        response = await self.client.check(body=request)

        return response.allowed

    async def write_relation(self, relation_tuple: RelationTuple) -> None:
        await self.client.write_tuples(body=[self._to_client_tuple(relation_tuple)])

    async def delete_relation(self, relation_tuple: RelationTuple) -> None:
        await self.client.delete_tuples(body=[self._to_client_tuple(relation_tuple)])

    async def delete_relation_if_exists(self, relation_tuple: RelationTuple) -> None:
        options: dict[str, Any] = {"conflict": ConflictOptions(on_missing_deletes=ClientWriteRequestOnMissingDeletes.IGNORE)}
        await self.client.delete_tuples(body=[self._to_client_tuple(relation_tuple)], options=options)

    async def write_and_delete_relations(self, writes: list[RelationTuple], deletes: list[RelationTuple]) -> None:
        """
        Apply the writes and the deletes in one OpenFGA Write request, which OpenFGA applies atomically.

        Writing a tuple that already exists or deleting one that does not is ignored (`on_duplicate` / `on_missing` = `ignore`,
        OpenFGA >= v1.10.0), so callers send the tuples to hold and to remove without reading first. Any other invalid tuple
        rejects the whole request.

        Raises ValueError above OpenFGA's per-request limit instead of splitting the request, which would break atomicity.
        """
        tuple_count = len(writes) + len(deletes)
        if tuple_count > self.MAX_TUPLES_PER_WRITE:
            raise ValueError(f"Cannot write and delete {tuple_count} tuples in one OpenFGA request (limit: {self.MAX_TUPLES_PER_WRITE}).")
        if tuple_count == 0:
            return

        body = ClientWriteRequest(
            writes=[self._to_client_tuple(relation_tuple) for relation_tuple in writes],
            deletes=[self._to_client_tuple(relation_tuple) for relation_tuple in deletes],
        )
        options: dict[str, Any] = {
            "conflict": ConflictOptions(
                on_duplicate_writes=ClientWriteRequestOnDuplicateWrites.IGNORE,
                on_missing_deletes=ClientWriteRequestOnMissingDeletes.IGNORE,
            )
        }
        await self.client.write(body=body, options=options)

    async def read_relations(self, object: AuthorizationObject, relation: AuthorizationRelation | None = None) -> list[RelationTuple]:
        request = ReadRequestTupleKey(object=str(object), relation=None if relation is None else str(relation))
        relation_tuples: list[RelationTuple] = []
        continuation_token = ""
        while True:
            options: dict[str, Any] = {"page_size": self.READ_PAGE_SIZE}
            if continuation_token:
                options["continuation_token"] = continuation_token
            page = await self.client.read(body=request, options=options)
            relation_tuples.extend(self._to_relation_tuple(stored.key) for stored in page.tuples)
            continuation_token = page.continuation_token or ""
            if not continuation_token:
                return relation_tuples

    @staticmethod
    def _to_client_tuple(relation_tuple: RelationTuple) -> ClientTuple:
        return ClientTuple(user=str(relation_tuple.subject), relation=str(relation_tuple.relation), object=str(relation_tuple.object))

    @classmethod
    def _to_relation_tuple(cls, tuple_key: TupleKey) -> RelationTuple:
        object = cls._to_authorization_object(tuple_key.object)
        relation = cls.RELATIONS_BY_OBJECT_TYPE[object.type](tuple_key.relation)

        return RelationTuple(subject=cls._to_authorization_object(tuple_key.user), relation=relation, object=object)

    @staticmethod
    def _to_authorization_object(value: str) -> AuthorizationObject:
        object_type, object_id = value.split(":", maxsplit=1)

        return AuthorizationObject(type=AuthorizationObjectType(object_type), id=object_id)
