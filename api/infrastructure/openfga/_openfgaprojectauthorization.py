from api.domain.authorization.entities import AuthorizationObject, OrganizationRelation, PlatformRelation, ProjectRelation, RelationTuple
from api.domain.project import ProjectAuthorization
from api.infrastructure.openfga._openfgaauthorizationclient import OpenFgaAuthorizationClient


class OpenFgaProjectAuthorization(ProjectAuthorization):
    def __init__(self, openfga_client: OpenFgaAuthorizationClient):
        self.openfga_client = openfga_client

    async def can_read_project(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_READ_PROJECT, object=platform_object)

    async def can_read_my_project(self, user_id: int, project_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        project_object = AuthorizationObject.project(project_id)

        return await self.openfga_client.check(subject=user_subject, relation=ProjectRelation.CAN_READ, object=project_object)

    async def can_read_my_projects(self, user_id: int, organization_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        organization_object = AuthorizationObject.organization(organization_id)

        # temporary solution until we implement the user-project relation in OpenFGA. For now, we check if the user has access to the organization, which give read access to all projects in that organization.
        return await self.openfga_client.check(subject=user_subject, relation=OrganizationRelation.USER, object=organization_object)

    async def can_update_project(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_UPDATE_PROJECT, object=platform_object)

    async def can_update_my_project(self, user_id: int, project_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        project_object = AuthorizationObject.project(project_id)

        return await self.openfga_client.check(subject=user_subject, relation=ProjectRelation.CAN_UPDATE, object=project_object)

    async def can_create_project_user(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_CREATE_PROJECT_USER, object=platform_object)

    async def can_create_my_project_user(self, user_id: int, project_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        project_object = AuthorizationObject.project(project_id)

        return await self.openfga_client.check(subject=user_subject, relation=ProjectRelation.CAN_CREATE_USER, object=project_object)

    async def can_update_project_user(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_UPDATE_PROJECT_USER, object=platform_object)

    async def can_update_my_project_user(self, user_id: int, project_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        project_object = AuthorizationObject.project(project_id)

        return await self.openfga_client.check(subject=user_subject, relation=ProjectRelation.CAN_UPDATE_USER, object=project_object)

    async def can_delete_project_user(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_DELETE_PROJECT_USER, object=platform_object)

    async def can_delete_my_project_user(self, user_id: int, project_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        project_object = AuthorizationObject.project(project_id)

        return await self.openfga_client.check(subject=user_subject, relation=ProjectRelation.CAN_DELETE_USER, object=project_object)

    async def can_delete_project(self, user_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        platform_object = AuthorizationObject.platform()

        return await self.openfga_client.check(subject=user_subject, relation=PlatformRelation.CAN_DELETE_PROJECT, object=platform_object)

    async def can_delete_my_project(self, user_id: int, project_id: int) -> bool:
        user_subject = AuthorizationObject.user(user_id)
        project_object = AuthorizationObject.project(project_id)

        return await self.openfga_client.check(subject=user_subject, relation=ProjectRelation.CAN_DELETE, object=project_object)

    async def register_project(self, project_id: int, organization_id: int) -> None:
        organization_subject = AuthorizationObject.organization(organization_id)
        project_object = AuthorizationObject.project(project_id)

        relation_tuple = RelationTuple(subject=organization_subject, relation=ProjectRelation.ORGANIZATION, object=project_object)

        await self.openfga_client.write_relation(relation_tuple)

    async def unregister_project(self, project_id: int, organization_id: int) -> None:
        organization_subject = AuthorizationObject.organization(organization_id)
        project_object = AuthorizationObject.project(project_id)

        relation_tuple = RelationTuple(subject=organization_subject, relation=ProjectRelation.ORGANIZATION, object=project_object)

        await self.openfga_client.delete_relation(relation_tuple)

    async def add_project_admin(self, project_id: int, user_id: int) -> None:
        user_subject = AuthorizationObject.user(user_id)
        project_object = AuthorizationObject.project(project_id)

        relation_tuple = RelationTuple(subject=user_subject, relation=ProjectRelation.ADMIN, object=project_object)

        await self.openfga_client.write_relation(relation_tuple)

    async def add_project_user(self, project_id: int, user_id: int) -> None:
        user_subject = AuthorizationObject.user(user_id)
        project_object = AuthorizationObject.project(project_id)

        relation_tuple = RelationTuple(subject=user_subject, relation=ProjectRelation.USER, object=project_object)

        await self.openfga_client.write_relation(relation_tuple)

    async def remove_project_admin(self, project_id: int, user_id: int) -> None:
        user_subject = AuthorizationObject.user(user_id)
        project_object = AuthorizationObject.project(project_id)

        relation_tuple = RelationTuple(subject=user_subject, relation=ProjectRelation.ADMIN, object=project_object)

        await self.openfga_client.delete_relation_if_exists(relation_tuple)

    async def remove_project_user(self, project_id: int, user_id: int) -> None:
        user_subject = AuthorizationObject.user(user_id)
        project_object = AuthorizationObject.project(project_id)

        relation_tuple = RelationTuple(subject=user_subject, relation=ProjectRelation.USER, object=project_object)

        await self.openfga_client.delete_relation_if_exists(relation_tuple)
