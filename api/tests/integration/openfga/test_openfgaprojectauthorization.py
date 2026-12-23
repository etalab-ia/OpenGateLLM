from openfga_sdk.client.models import ClientTuple
from openfga_sdk.models import ReadRequestTupleKey
import pytest
import pytest_asyncio

from api.infrastructure.openfga._openfgaprojectauthorization import OpenFgaProjectAuthorization

PROJECT_ID = 1
ORGANIZATION_ID = 2
MEMBER_ID = 3
NON_MEMBER_ID = 4


@pytest.fixture
def project_authorization(authorization_client) -> OpenFgaProjectAuthorization:
    return OpenFgaProjectAuthorization(openfga_client=authorization_client)


@pytest.mark.asyncio(loop_scope="session")
async def test_should_link_the_project_to_its_organization_when_registering_the_project(project_authorization, openfga_client):
    # Act
    await project_authorization.register_project(project_id=PROJECT_ID, organization_id=ORGANIZATION_ID)

    # Assert
    response = await openfga_client.read(ReadRequestTupleKey(object=f"project:{PROJECT_ID}"))
    assert [(stored.key.user, stored.key.relation, stored.key.object) for stored in response.tuples] == [
        (f"organization:{ORGANIZATION_ID}", "organization", f"project:{PROJECT_ID}")
    ]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_unlink_the_project_from_its_organization_when_unregistering_the_project(project_authorization, openfga_client):
    # Arrange
    await project_authorization.register_project(project_id=PROJECT_ID, organization_id=ORGANIZATION_ID)

    # Act
    await project_authorization.unregister_project(project_id=PROJECT_ID, organization_id=ORGANIZATION_ID)

    # Assert
    response = await openfga_client.read(ReadRequestTupleKey(object=f"project:{PROJECT_ID}"))
    assert response.tuples == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_make_the_user_admin_of_the_project_when_adding_them_as_admin(project_authorization, openfga_client):
    # Act
    await project_authorization.add_project_admin(project_id=PROJECT_ID, user_id=MEMBER_ID)

    # Assert
    response = await openfga_client.read(ReadRequestTupleKey(object=f"project:{PROJECT_ID}"))
    assert [(stored.key.user, stored.key.relation, stored.key.object) for stored in response.tuples] == [
        (f"user:{MEMBER_ID}", "admin", f"project:{PROJECT_ID}")
    ]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_make_the_user_user_of_the_project_when_adding_them_as_user(project_authorization, openfga_client):
    # Act
    await project_authorization.add_project_user(project_id=PROJECT_ID, user_id=MEMBER_ID)

    # Assert
    response = await openfga_client.read(ReadRequestTupleKey(object=f"project:{PROJECT_ID}"))
    assert [(stored.key.user, stored.key.relation, stored.key.object) for stored in response.tuples] == [
        (f"user:{MEMBER_ID}", "user", f"project:{PROJECT_ID}")
    ]


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("relation", ["admin", "user"])
async def test_should_remove_the_user_from_the_project_when_removing_them_with_their_relation(project_authorization, openfga_client, relation):
    # Arrange
    await openfga_client.write_tuples(
        [
            ClientTuple(user=f"user:{MEMBER_ID}", relation=relation, object=f"project:{PROJECT_ID}"),
            ClientTuple(user=f"user:{NON_MEMBER_ID}", relation=relation, object=f"project:{PROJECT_ID}"),
        ]
    )
    remove = {"admin": project_authorization.remove_project_admin, "user": project_authorization.remove_project_user}[relation]

    # Act
    await remove(project_id=PROJECT_ID, user_id=MEMBER_ID)

    # Assert
    response = await openfga_client.read(ReadRequestTupleKey(object=f"project:{PROJECT_ID}"))
    assert [(stored.key.user, stored.key.relation) for stored in response.tuples] == [(f"user:{NON_MEMBER_ID}", relation)]


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.usefixtures("openfga_client")
async def test_should_not_raise_when_removing_a_user_who_is_not_in_the_project(project_authorization):
    # Act / Assert
    await project_authorization.remove_project_user(project_id=PROJECT_ID, user_id=MEMBER_ID)


@pytest.mark.asyncio(loop_scope="session")
class TestCanReadMyProject:
    @pytest_asyncio.fixture(autouse=True)
    async def project_user(self, openfga_client):
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="user", object=f"project:{PROJECT_ID}")])

    async def test_should_allow_when_the_user_is_a_user_of_the_project(self, project_authorization):
        # Act
        allowed = await project_authorization.can_read_my_project(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is True

    async def test_should_deny_when_the_user_is_not_in_the_project(self, project_authorization):
        # Act
        allowed = await project_authorization.can_read_my_project(user_id=NON_MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is False

    async def test_should_deny_a_platform_admin_who_is_not_in_the_project(self, project_authorization, platform_admin_id):
        # Act
        allowed = await project_authorization.can_read_my_project(user_id=platform_admin_id, project_id=PROJECT_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanReadMyProjects:
    @pytest_asyncio.fixture(autouse=True)
    async def member_of_a_platform_organization(self, openfga_client):
        await openfga_client.write_tuples(
            [
                ClientTuple(user="platform:api", relation="platform", object=f"organization:{ORGANIZATION_ID}"),
                ClientTuple(user=f"user:{MEMBER_ID}", relation="user", object=f"organization:{ORGANIZATION_ID}"),
            ]
        )

    async def test_should_allow_a_member_of_the_organization(self, project_authorization):
        # Act
        allowed = await project_authorization.can_read_my_projects(user_id=MEMBER_ID, organization_id=ORGANIZATION_ID)

        # Assert
        assert allowed is True

    async def test_should_deny_a_user_who_is_not_a_member_of_the_organization(self, project_authorization):
        # Act
        allowed = await project_authorization.can_read_my_projects(user_id=NON_MEMBER_ID, organization_id=ORGANIZATION_ID)

        # Assert
        assert allowed is False

    async def test_should_deny_a_platform_admin_who_is_not_a_member_of_the_organization(self, project_authorization, platform_admin_id):
        # Act
        allowed = await project_authorization.can_read_my_projects(user_id=platform_admin_id, organization_id=ORGANIZATION_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanReadProject:
    async def test_should_allow_a_platform_admin(self, project_authorization, platform_admin_id):
        # Act
        allowed = await project_authorization.can_read_project(user_id=platform_admin_id)

        # Assert
        assert allowed is True

    @pytest.mark.usefixtures("platform_admin_id")
    async def test_should_deny_a_user_who_is_not_a_platform_admin(self, project_authorization):
        # Act
        allowed = await project_authorization.can_read_project(user_id=NON_MEMBER_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanDeleteProject:
    async def test_should_allow_a_platform_admin(self, project_authorization, platform_admin_id):
        # Act
        allowed = await project_authorization.can_delete_project(user_id=platform_admin_id)

        # Assert
        assert allowed is True

    @pytest.mark.usefixtures("platform_admin_id")
    async def test_should_deny_a_user_who_is_not_a_platform_admin(self, project_authorization):
        # Act
        allowed = await project_authorization.can_delete_project(user_id=NON_MEMBER_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanUpdateProject:
    async def test_should_allow_a_platform_admin(self, project_authorization, platform_admin_id):
        # Act
        allowed = await project_authorization.can_update_project(user_id=platform_admin_id)

        # Assert
        assert allowed is True

    @pytest.mark.usefixtures("platform_admin_id")
    async def test_should_deny_a_user_who_is_not_a_platform_admin(self, project_authorization):
        # Act
        allowed = await project_authorization.can_update_project(user_id=NON_MEMBER_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanUpdateMyProject:
    async def test_should_allow_an_admin_of_the_project(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="admin", object=f"project:{PROJECT_ID}")])

        # Act
        allowed = await project_authorization.can_update_my_project(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is True

    async def test_should_allow_an_admin_of_the_organization_of_the_project(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples(
            [
                ClientTuple(user=f"organization:{ORGANIZATION_ID}", relation="organization", object=f"project:{PROJECT_ID}"),
                ClientTuple(user=f"user:{MEMBER_ID}", relation="admin", object=f"organization:{ORGANIZATION_ID}"),
            ]
        )

        # Act
        allowed = await project_authorization.can_update_my_project(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is True

    async def test_should_deny_a_user_of_the_project_who_is_not_its_admin(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="user", object=f"project:{PROJECT_ID}")])

        # Act
        allowed = await project_authorization.can_update_my_project(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is False

    async def test_should_deny_a_platform_admin_who_is_not_admin_of_the_project(self, project_authorization, platform_admin_id):
        # Act
        allowed = await project_authorization.can_update_my_project(user_id=platform_admin_id, project_id=PROJECT_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanCreateProjectUser:
    async def test_should_allow_a_platform_admin(self, project_authorization, platform_admin_id):
        # Act
        allowed = await project_authorization.can_create_project_user(user_id=platform_admin_id)

        # Assert
        assert allowed is True

    @pytest.mark.usefixtures("platform_admin_id")
    async def test_should_deny_a_user_who_is_not_a_platform_admin(self, project_authorization):
        # Act
        allowed = await project_authorization.can_create_project_user(user_id=NON_MEMBER_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanCreateMyProjectUser:
    async def test_should_allow_an_admin_of_the_project(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="admin", object=f"project:{PROJECT_ID}")])

        # Act
        allowed = await project_authorization.can_create_my_project_user(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is True

    async def test_should_deny_a_user_of_the_project_who_is_not_its_admin(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="user", object=f"project:{PROJECT_ID}")])

        # Act
        allowed = await project_authorization.can_create_my_project_user(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanUpdateProjectUser:
    async def test_should_allow_a_platform_admin(self, project_authorization, platform_admin_id):
        # Act
        allowed = await project_authorization.can_update_project_user(user_id=platform_admin_id)

        # Assert
        assert allowed is True

    @pytest.mark.usefixtures("platform_admin_id")
    async def test_should_deny_a_user_who_is_not_a_platform_admin(self, project_authorization):
        # Act
        allowed = await project_authorization.can_update_project_user(user_id=NON_MEMBER_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanUpdateMyProjectUser:
    async def test_should_allow_an_admin_of_the_project(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="admin", object=f"project:{PROJECT_ID}")])

        # Act
        allowed = await project_authorization.can_update_my_project_user(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is True

    async def test_should_deny_a_user_of_the_project_who_is_not_its_admin(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="user", object=f"project:{PROJECT_ID}")])

        # Act
        allowed = await project_authorization.can_update_my_project_user(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanDeleteProjectUser:
    async def test_should_allow_a_platform_admin(self, project_authorization, platform_admin_id):
        # Act
        allowed = await project_authorization.can_delete_project_user(user_id=platform_admin_id)

        # Assert
        assert allowed is True

    @pytest.mark.usefixtures("platform_admin_id")
    async def test_should_deny_a_user_who_is_not_a_platform_admin(self, project_authorization):
        # Act
        allowed = await project_authorization.can_delete_project_user(user_id=NON_MEMBER_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanDeleteMyProjectUser:
    async def test_should_allow_an_admin_of_the_project(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="admin", object=f"project:{PROJECT_ID}")])

        # Act
        allowed = await project_authorization.can_delete_my_project_user(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is True

    async def test_should_deny_a_user_of_the_project_who_is_not_its_admin(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="user", object=f"project:{PROJECT_ID}")])

        # Act
        allowed = await project_authorization.can_delete_my_project_user(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is False


@pytest.mark.asyncio(loop_scope="session")
class TestCanDeleteMyProject:
    async def test_should_allow_an_admin_of_the_project(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="admin", object=f"project:{PROJECT_ID}")])

        # Act
        allowed = await project_authorization.can_delete_my_project(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is True

    async def test_should_allow_an_admin_of_the_organization_of_the_project(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples(
            [
                ClientTuple(user=f"organization:{ORGANIZATION_ID}", relation="organization", object=f"project:{PROJECT_ID}"),
                ClientTuple(user=f"user:{MEMBER_ID}", relation="admin", object=f"organization:{ORGANIZATION_ID}"),
            ]
        )

        # Act
        allowed = await project_authorization.can_delete_my_project(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is True

    async def test_should_deny_a_user_of_the_project_who_is_not_its_admin(self, project_authorization, openfga_client):
        # Arrange
        await openfga_client.write_tuples([ClientTuple(user=f"user:{MEMBER_ID}", relation="user", object=f"project:{PROJECT_ID}")])

        # Act
        allowed = await project_authorization.can_delete_my_project(user_id=MEMBER_ID, project_id=PROJECT_ID)

        # Assert
        assert allowed is False

    async def test_should_deny_a_platform_admin_who_is_not_admin_of_the_project(self, project_authorization, platform_admin_id):
        # Act
        allowed = await project_authorization.can_delete_my_project(user_id=platform_admin_id, project_id=PROJECT_ID)

        # Assert
        assert allowed is False
