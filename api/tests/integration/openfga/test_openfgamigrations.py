from collections.abc import Awaitable, Callable

import asyncpg
from openfga_sdk.client import OpenFgaClient
from openfga_sdk.client.models import ClientTuple
from openfga_sdk.models import ReadRequestTupleKey
import pytest
import pytest_asyncio
from sqlalchemy import text

from api.domain.project.entities import ProjectUserRole
from api.infrastructure.openfga.migrations import (
    OpenFgaMigrationClient,
    m001_platform_admins,
    m002_organizations_platform,
    m003_organizations_users,
    m004_projects_organization,
    m005_project_users,
)
from api.tests.integration.factories.sql import OrganizationSQLFactory, ProjectSQLFactory, ProjectUserSQLFactory, UserSQLFactory
from api.tests.integration.openfgafixtures import TEST_OPENFGA_API_TOKEN, TEST_OPENFGA_URL


@pytest_asyncio.fixture
async def migration_client(openfga_client) -> OpenFgaMigrationClient:
    store = await openfga_client.get_store()
    migration_client = OpenFgaMigrationClient(url=TEST_OPENFGA_URL, api_token=TEST_OPENFGA_API_TOKEN, store_name=store.name)
    await migration_client.connect()

    yield migration_client

    await migration_client.aclose()


@pytest_asyncio.fixture
async def postgres_connection(db_session) -> asyncpg.Connection:
    """The asyncpg connection under the test session: the migration sees the factory rows, and they are still rolled back."""
    connection = await db_session.connection()
    raw_connection = await connection.get_raw_connection()
    return raw_connection.driver_connection


async def read_stored_relations(openfga_client: OpenFgaClient) -> list[tuple[str, str, str]]:
    response = await openfga_client.read(ReadRequestTupleKey())
    return [(stored.key.user, stored.key.relation, stored.key.object) for stored in response.tuples]


@pytest_asyncio.fixture
async def create_user_with_permission(db_session) -> Callable[[str], Awaitable[int]]:
    """The tables `m001` reads are gone from the models: recreate them in the transaction of the test, which is rolled back."""
    await db_session.execute(text("CREATE TABLE permission (role_id integer NOT NULL, permission varchar NOT NULL)"))
    await db_session.execute(text('ALTER TABLE "user" ADD COLUMN role_id integer'))

    async def create(permission: str) -> int:
        user = UserSQLFactory()
        await db_session.flush()
        await db_session.execute(text("INSERT INTO permission VALUES (1, :permission)"), {"permission": permission})
        await db_session.execute(text('UPDATE "user" SET role_id = 1 WHERE id = :id'), {"id": user.id})
        return user.id

    return create


@pytest.mark.asyncio(loop_scope="session")
async def test_should_grant_admin_when_the_user_role_holds_the_admin_permission(
    postgres_connection, create_user_with_permission, openfga_client, migration_client
):
    # Arrange
    user_id = await create_user_with_permission("ADMIN")

    # Act
    report = await m001_platform_admins.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"admins_found": 1, "granted": 1, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == [(f"user:{user_id}", "admin", "platform:api")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_skip_the_user_when_already_admin(postgres_connection, create_user_with_permission, openfga_client, migration_client):
    # Arrange
    user_id = await create_user_with_permission("ADMIN")
    await openfga_client.write_tuples([ClientTuple(user=f"user:{user_id}", relation="admin", object="platform:api")])

    # Act
    report = await m001_platform_admins.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"admins_found": 1, "granted": 0, "already_granted": 1}
    assert await read_stored_relations(openfga_client) == [(f"user:{user_id}", "admin", "platform:api")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_not_grant_admin_when_the_user_role_lacks_the_admin_permission(
    postgres_connection, create_user_with_permission, openfga_client, migration_client
):
    # Arrange
    await create_user_with_permission("READ_METRIC")

    # Act
    report = await m001_platform_admins.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"admins_found": 0, "granted": 0, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_write_no_admin_when_dry_run(postgres_connection, create_user_with_permission, openfga_client, migration_client):
    # Arrange
    await create_user_with_permission("ADMIN")

    # Act
    report = await m001_platform_admins.run(connection=postgres_connection, openfga=migration_client, dry_run=True)

    # Assert
    assert report == {"admins_found": 1, "granted": 1, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_grant_no_admin_when_the_permission_table_does_not_exist(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    UserSQLFactory()
    await db_session.flush()

    # Act
    report = await m001_platform_admins.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"admins_found": 0, "granted": 0, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_attach_the_organization_to_the_platform(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    organization = OrganizationSQLFactory()
    await db_session.flush()

    # Act
    report = await m002_organizations_platform.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"organizations_found": 1, "granted": 1, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == [("platform:api", "platform", f"organization:{organization.id}")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_skip_the_organization_when_already_attached(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    organization = OrganizationSQLFactory()
    await db_session.flush()
    await openfga_client.write_tuples([ClientTuple(user="platform:api", relation="platform", object=f"organization:{organization.id}")])

    # Act
    report = await m002_organizations_platform.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"organizations_found": 1, "granted": 0, "already_granted": 1}
    assert await read_stored_relations(openfga_client) == [("platform:api", "platform", f"organization:{organization.id}")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_attach_no_organization_when_dry_run(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    OrganizationSQLFactory()
    await db_session.flush()

    # Act
    report = await m002_organizations_platform.run(connection=postgres_connection, openfga=migration_client, dry_run=True)

    # Assert
    assert report == {"organizations_found": 1, "granted": 1, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_write_the_user_on_their_organization(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    user = UserSQLFactory()
    await db_session.flush()

    # Act
    report = await m003_organizations_users.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"users_found": 1, "granted": 1, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == [(f"user:{user.id}", "user", f"organization:{user.organization_id}")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_skip_the_user_when_already_in_the_organization(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    user = UserSQLFactory()
    await db_session.flush()
    await openfga_client.write_tuples([ClientTuple(user=f"user:{user.id}", relation="user", object=f"organization:{user.organization_id}")])

    # Act
    report = await m003_organizations_users.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"users_found": 1, "granted": 0, "already_granted": 1}
    assert await read_stored_relations(openfga_client) == [(f"user:{user.id}", "user", f"organization:{user.organization_id}")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_write_no_user_when_dry_run(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    UserSQLFactory()
    await db_session.flush()

    # Act
    report = await m003_organizations_users.run(connection=postgres_connection, openfga=migration_client, dry_run=True)

    # Assert
    assert report == {"users_found": 1, "granted": 1, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_link_the_project_to_its_organization(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    project = ProjectSQLFactory()
    await db_session.flush()

    # Act
    report = await m004_projects_organization.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"projects_found": 1, "granted": 1, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == [(f"organization:{project.organization_id}", "organization", f"project:{project.id}")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_skip_the_project_when_already_linked(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    project = ProjectSQLFactory()
    await db_session.flush()
    await openfga_client.write_tuples(
        [ClientTuple(user=f"organization:{project.organization_id}", relation="organization", object=f"project:{project.id}")]
    )

    # Act
    report = await m004_projects_organization.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"projects_found": 1, "granted": 0, "already_granted": 1}
    assert await read_stored_relations(openfga_client) == [(f"organization:{project.organization_id}", "organization", f"project:{project.id}")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_link_no_project_when_dry_run(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    ProjectSQLFactory()
    await db_session.flush()

    # Act
    report = await m004_projects_organization.run(connection=postgres_connection, openfga=migration_client, dry_run=True)

    # Assert
    assert report == {"projects_found": 1, "granted": 1, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_write_the_relation_of_each_project_user(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    admin = ProjectUserSQLFactory(role=ProjectUserRole.ADMIN)
    user = ProjectUserSQLFactory(project=admin.project, role=ProjectUserRole.USER)
    await db_session.flush()

    # Act
    report = await m005_project_users.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"project_users_found": 2, "granted": 2, "already_granted": 0}
    assert sorted(await read_stored_relations(openfga_client)) == sorted(
        [(f"user:{admin.user_id}", "admin", f"project:{admin.project_id}"), (f"user:{user.user_id}", "user", f"project:{user.project_id}")]
    )


@pytest.mark.asyncio(loop_scope="session")
async def test_should_skip_the_project_user_when_already_written(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    project_user = ProjectUserSQLFactory(role=ProjectUserRole.USER)
    await db_session.flush()
    await openfga_client.write_tuples(
        [ClientTuple(user=f"user:{project_user.user_id}", relation="user", object=f"project:{project_user.project_id}")]
    )

    # Act
    report = await m005_project_users.run(connection=postgres_connection, openfga=migration_client, dry_run=False)

    # Assert
    assert report == {"project_users_found": 1, "granted": 0, "already_granted": 1}
    assert await read_stored_relations(openfga_client) == [(f"user:{project_user.user_id}", "user", f"project:{project_user.project_id}")]


@pytest.mark.asyncio(loop_scope="session")
async def test_should_write_no_project_user_when_dry_run(db_session, postgres_connection, openfga_client, migration_client):
    # Arrange
    ProjectUserSQLFactory()
    await db_session.flush()

    # Act
    report = await m005_project_users.run(connection=postgres_connection, openfga=migration_client, dry_run=True)

    # Assert
    assert report == {"project_users_found": 1, "granted": 1, "already_granted": 0}
    assert await read_stored_relations(openfga_client) == []
