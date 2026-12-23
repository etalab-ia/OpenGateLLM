from datetime import UTC, datetime

import pytest
from sqlalchemy import select

from api.domain import SortOrder
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.project.entities import Project, ProjectSortField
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
class TestGetDefaultProject:
    async def test_should_return_the_default_project_of_the_organization(self, repository, db_session):
        # Arrange
        organization = OrganizationSQLFactory()
        ProjectSQLFactory(organization=organization)
        default_project = ProjectSQLFactory(organization=organization, default=True)
        ProjectSQLFactory(default=True)
        await db_session.flush()

        # Act
        result = await repository.get_default_project(organization_id=organization.id)

        # Assert
        assert result.id == default_project.id
        assert result.default is True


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


@pytest.mark.asyncio(loop_scope="session")
class TestGetProjectsPage:
    async def test_should_return_only_the_projects_of_the_organization_with_their_total(self, repository, db_session):
        # Arrange
        organization = OrganizationSQLFactory()
        projects = ProjectSQLFactory.create_batch(3, organization=organization)
        ProjectSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.get_projects_page(
            organization_id=organization.id, limit=2, offset=1, sort_by=ProjectSortField.ID, sort_order=SortOrder.ASC
        )

        # Assert
        assert result.total == 3
        assert [project.id for project in result.data] == [project.id for project in projects[1:]]

    async def test_should_sort_the_projects_by_the_requested_field_and_order(self, repository, db_session):
        # Arrange
        organization = OrganizationSQLFactory()
        ProjectSQLFactory(organization=organization, name="Project A")
        ProjectSQLFactory(organization=organization, name="Project C")
        ProjectSQLFactory(organization=organization, name="Project B")
        await db_session.flush()

        # Act
        result = await repository.get_projects_page(
            organization_id=organization.id, limit=10, offset=0, sort_by=ProjectSortField.NAME, sort_order=SortOrder.DESC
        )

        # Assert
        assert [project.name for project in result.data] == ["Project C", "Project B", "Project A"]

    async def test_should_return_the_total_when_the_offset_is_past_the_last_project(self, repository, db_session):
        # Arrange
        organization = OrganizationSQLFactory()
        ProjectSQLFactory.create_batch(2, organization=organization)
        await db_session.flush()

        # Act
        result = await repository.get_projects_page(
            organization_id=organization.id, limit=10, offset=5, sort_by=ProjectSortField.ID, sort_order=SortOrder.ASC
        )

        # Assert
        assert result.total == 2
        assert result.data == []

    @pytest.mark.usefixtures("db_session")
    async def test_should_return_an_empty_page_when_the_organization_is_unknown(self, repository):
        # Act
        result = await repository.get_projects_page(
            organization_id=UNKNOWN_ORGANIZATION_ID, limit=10, offset=0, sort_by=ProjectSortField.ID, sort_order=SortOrder.ASC
        )

        # Assert
        assert result.total == 0
        assert result.data == []


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateProject:
    async def test_should_rename_and_return_the_project_when_it_exists(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory(name="old-name", updated=datetime(2020, 1, 1, tzinfo=UTC))
        await db_session.flush()
        loaded = await repository.get_project_by_id(project_id=project.id)

        # Act
        result = await repository.update_project(project=loaded.with_name("new-name"))

        # Assert
        assert result == loaded.model_copy(update={"name": "new-name", "updated": result.updated})
        assert result.updated > loaded.updated
        stored = await db_session.scalar(select(ProjectTable).where(ProjectTable.id == project.id))
        assert stored.name == "new-name"

    async def test_should_return_project_not_found_when_the_project_is_unknown(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory()
        await db_session.flush()
        loaded = await repository.get_project_by_id(project_id=project.id)

        # Act
        result = await repository.update_project(project=loaded.model_copy(update={"id": UNKNOWN_PROJECT_ID}))

        # Assert
        assert result == ProjectNotFoundError(id=UNKNOWN_PROJECT_ID)


@pytest.mark.asyncio(loop_scope="session")
class TestDeleteProject:
    async def test_should_delete_and_return_the_project_when_it_exists(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory(name="to-delete")
        await db_session.flush()

        # Act
        result = await repository.delete_project(project_id=project.id)

        # Assert
        assert result == Project(
            id=project.id,
            name="to-delete",
            organization_id=project.organization_id,
            default=project.default,
            created=project.created,
            updated=project.updated,
        )
        assert await db_session.scalar(select(ProjectTable).where(ProjectTable.id == project.id)) is None

    @pytest.mark.usefixtures("db_session")
    async def test_should_return_project_not_found_when_the_project_is_unknown(self, repository):
        # Act
        result = await repository.delete_project(project_id=UNKNOWN_PROJECT_ID)

        # Assert
        assert result == ProjectNotFoundError(id=UNKNOWN_PROJECT_ID)
