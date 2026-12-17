from api.domain.authorization.entities import AuthorizationObject, PlatformRelation, RelationTuple
from api.domain.user import UserAuthorization
from api.domain.user.entities import PlatformAccess, PlatformPermission
from api.infrastructure.openfga._openfgaauthorizationclient import OpenFgaAuthorizationClient


class OpenFgaUserAuthorization(UserAuthorization):
    def __init__(self, openfga_client: OpenFgaAuthorizationClient):
        self.openfga_client = openfga_client

    async def can_create_user(self, user_id: int, organization_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        res = await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_CREATE_USER, object=platform_object)

        return res

    async def can_delete_user(self, user_id: int, target_user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        res = await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_DELETE_USER, object=platform_object)

        return res

    async def can_read_users(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        res = await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_READ_USER, object=platform_object)

        return res

    async def can_read_user(self, user_id: int, target_user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        res = await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_READ_USER, object=platform_object)

        return res

    async def can_update_user(self, user_id: int, target_user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        res = await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_UPDATE_USER, object=platform_object)

        return res

    async def grant_platform_admin(self, user_id: int) -> None:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        relation_tuple = RelationTuple(subject=user_subject, relation=PlatformRelation.ADMIN, object=platform_object)

        await self.openfga_client.write_relation(relation_tuple)

    async def revoke_platform_admin(self, user_id: int) -> None:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        relation_tuple = RelationTuple(subject=user_subject, relation=PlatformRelation.ADMIN, object=platform_object)

        await self.openfga_client.delete_relation_if_exists(relation_tuple)

    async def is_platform_admin(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.ADMIN, object=platform_object)

    async def get_platform_access(self, user_id: int) -> PlatformAccess:
        accesses = await self.get_platform_accesses()

        return accesses.get(user_id, PlatformAccess())

    async def get_platform_accesses(self) -> dict[int, PlatformAccess]:
        """Read the tuples of the platform once; a user without any tuple is absent, which means no access."""
        relations_by_user_id: dict[int, set[PlatformRelation]] = {}
        for relation_tuple in await self.openfga_client.read_relations(AuthorizationObject.platform()):
            relations_by_user_id.setdefault(int(relation_tuple.subject.id), set()).add(relation_tuple.relation)

        return {user_id: self._to_platform_access(relations) for user_id, relations in relations_by_user_id.items()}

    async def change_platform_access(self, user_id: int, access: PlatformAccess) -> None:
        """Replace the user's platform tuples with exactly `access` in one request: write the relations it holds, delete all the others."""
        held_relations = (
            {PlatformRelation.ADMIN} if access.is_admin else {self._to_platform_relation(permission) for permission in access.permissions}
        )
        assignable_relations = {PlatformRelation.ADMIN} | {self._to_platform_relation(permission) for permission in PlatformPermission}

        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()
        writes = [RelationTuple(subject=user_subject, relation=relation, object=platform_object) for relation in held_relations]
        deletes = [
            RelationTuple(subject=user_subject, relation=relation, object=platform_object) for relation in assignable_relations - held_relations
        ]

        await self.openfga_client.write_and_delete_relations(writes=writes, deletes=deletes)

    @staticmethod
    def _to_platform_relation(permission: PlatformPermission) -> PlatformRelation:
        return PlatformRelation(permission.value)

    @staticmethod
    def _to_platform_access(relations: set[PlatformRelation]) -> PlatformAccess:
        permissions = frozenset(PlatformPermission(relation.value) for relation in relations if relation != PlatformRelation.ADMIN)

        return PlatformAccess(is_admin=PlatformRelation.ADMIN in relations, permissions=permissions)
