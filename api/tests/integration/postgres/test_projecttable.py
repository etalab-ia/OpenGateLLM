import pytest
from sqlalchemy import delete, insert, select
from sqlalchemy.exc import IntegrityError

from api.infrastructure.postgres.models import Organization as OrganizationTable
from api.infrastructure.postgres.models import Project as ProjectTable
from api.tests.integration.factories.sql import OrganizationSQLFactory, ProjectSQLFactory

UNKNOWN_ORGANIZATION_ID = 999_999


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("organization_id", [None, UNKNOWN_ORGANIZATION_ID], ids=["without_organization", "with_unknown_organization"])
async def test_should_reject_the_project_when_its_organization_is_missing_or_unknown(db_session, organization_id):
    # Act / Assert
    with pytest.raises(IntegrityError):
        await db_session.execute(insert(ProjectTable).values(name="Project", organization_id=organization_id))


@pytest.mark.asyncio(loop_scope="session")
async def test_should_delete_the_projects_when_their_organization_is_deleted(db_session):
    # Arrange
    organization = OrganizationSQLFactory()
    ProjectSQLFactory.create_batch(2, organization=organization)
    await db_session.flush()

    # Act
    await db_session.execute(delete(OrganizationTable).where(OrganizationTable.id == organization.id))

    # Assert
    assert (await db_session.scalars(select(ProjectTable).where(ProjectTable.organization_id == organization.id))).all() == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_reject_a_second_default_project_in_the_same_organization(db_session):
    # Arrange
    organization = OrganizationSQLFactory()
    ProjectSQLFactory(organization=organization, default=True)
    await db_session.flush()

    # Act / Assert
    with pytest.raises(IntegrityError):
        await db_session.execute(insert(ProjectTable).values(name="Project", organization_id=organization.id, default=True))
