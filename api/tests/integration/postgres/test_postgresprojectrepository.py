import pytest
from sqlalchemy import select

from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.project.entities import Project
from api.domain.project.errors import ProjectNotFoundError
from api.infrastructure.postgres import PostgresProjectRepository
from api.infrastructure.postgres.models import Project as ProjectTable
from api.tests.integration.factories.sql import OrganizationSQLFactory, ProjectSQLFactory

UNKNOWN_ORGANIZATION_ID = 999_999
UNKNOWN_PROJECT_ID = 999_999


@pytest.fixture
def repository(db_session) -> PostgresProjectRepository:
    return PostgresProjectRepository(postgres_session=db_session)


@pytest.mark.asyncio(loop_scope="session")
class TestCreateProject:
    @pytest.mark.parametrize("default", [True, False])
    async def test_should_persist_and_return_the_project_when_the_organization_exists(self, repository, db_session, default):
        # Arrange
        organization = OrganizationSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.create_project(organization_id=organization.id, name="Default project", default=default)

        # Assert
        stored = await db_session.scalar(select(ProjectTable).where(ProjectTable.id == result.id))
        assert stored.default is default
        assert result == Project(
            id=stored.id,
            name="Default project",
            organization_id=organization.id,
            default=default,
            created=stored.created,
            updated=stored.updated,
        )

    async def test_should_return_organization_not_found_when_the_organization_is_unknown(self, repository):
        # Act
        result = await repository.create_project(organization_id=UNKNOWN_ORGANIZATION_ID, name="Default project", default=True)

        # Assert
        assert result == OrganizationNotFoundError(id=UNKNOWN_ORGANIZATION_ID)


@pytest.mark.asyncio(loop_scope="session")
class TestGetProjectById:
    async def test_should_return_the_project_when_it_exists(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory(name="my-project")
        await db_session.flush()

        # Act
        result = await repository.get_project_by_id(project_id=project.id)

        # Assert
        assert result == Project(
            id=project.id,
            name="my-project",
            organization_id=project.organization_id,
            default=project.default,
            created=project.created,
            updated=project.updated,
        )

    @pytest.mark.usefixtures("db_session")
    async def test_should_return_project_not_found_when_the_project_is_unknown(self, repository):
        # Act
        result = await repository.get_project_by_id(project_id=UNKNOWN_PROJECT_ID)

        # Assert
        assert result == ProjectNotFoundError(id=UNKNOWN_PROJECT_ID)


@pytest.mark.asyncio(loop_scope="session")
class TestGetProjects:
    async def test_should_return_only_the_projects_of_the_organization(self, repository, db_session):
        # Arrange
        organization = OrganizationSQLFactory()
        projects = ProjectSQLFactory.create_batch(2, organization=organization)
        ProjectSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.get_projects(organization_id=organization.id)

        # Assert
        assert [project.id for project in result] == [project.id for project in projects]

    async def test_should_return_an_empty_list_when_the_organization_has_no_project(self, repository, db_session):
        # Arrange
        organization = OrganizationSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.get_projects(organization_id=organization.id)

        # Assert
        assert result == []
