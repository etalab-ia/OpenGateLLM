from sqlalchemy import asc, delete, desc, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from api.domain import SortOrder
from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.project import ProjectRepository
from api.domain.project.entities import Project, ProjectPage, ProjectSortField
from api.domain.project.errors import ProjectNotFoundError
from api.infrastructure.postgres._pagination import fetch_page_with_total
from api.infrastructure.postgres.models import Project as ProjectTable


class PostgresProjectRepository(ProjectRepository):
    def __init__(self, postgres_session: AsyncSession):
        self.postgres_session = postgres_session

    async def create_project(self, organization_id: int, name: str, default: bool) -> Project | OrganizationNotFoundError:
        statement = insert(ProjectTable).values(organization_id=organization_id, name=name, default=default).returning(ProjectTable)
        try:
            result = await self.postgres_session.execute(statement)
        except IntegrityError as e:
            if "project_organization_id_fkey" in str(e.orig):
                return OrganizationNotFoundError(id=organization_id)
            raise

        return Project.model_validate(result.scalar_one(), from_attributes=True)

    async def get_project_by_id(self, project_id: int) -> Project | ProjectNotFoundError:
        row = await self.postgres_session.scalar(select(ProjectTable).where(ProjectTable.id == project_id))
        if row is None:
            return ProjectNotFoundError(id=project_id)

        return Project.model_validate(row, from_attributes=True)

    async def get_default_project(self, organization_id: int) -> Project:
        statement = select(ProjectTable).where(ProjectTable.organization_id == organization_id, ProjectTable.default)
        row = (await self.postgres_session.execute(statement)).scalar_one()

        return Project.model_validate(row, from_attributes=True)

    async def get_projects(self, organization_id: int) -> list[Project]:
        statement = select(ProjectTable).where(ProjectTable.organization_id == organization_id).order_by(ProjectTable.id)
        rows = await self.postgres_session.scalars(statement)

        return [Project.model_validate(row, from_attributes=True) for row in rows]

    async def get_projects_page(self, organization_id: int, limit: int, offset: int, sort_by: ProjectSortField, sort_order: SortOrder) -> ProjectPage:
        sort_column = {
            ProjectSortField.ID: ProjectTable.id,
            ProjectSortField.NAME: ProjectTable.name,
            ProjectSortField.CREATED: ProjectTable.created,
            ProjectSortField.UPDATED: ProjectTable.updated,
        }[sort_by]
        order_fn = asc if sort_order == SortOrder.ASC else desc

        condition = ProjectTable.organization_id == organization_id
        projects_query = (
            select(ProjectTable, func.count().over().label("total")).where(condition).order_by(order_fn(sort_column)).offset(offset).limit(limit)
        )
        count_query = select(func.count()).select_from(ProjectTable).where(condition)
        rows, total = await fetch_page_with_total(self.postgres_session, projects_query, count_query)

        projects = [Project.model_validate(row[0], from_attributes=True) for row in rows]
        return ProjectPage(total=total, data=projects)

    async def update_project(self, project: Project) -> Project | ProjectNotFoundError:
        statement = update(ProjectTable).where(ProjectTable.id == project.id).values(name=project.name).returning(ProjectTable)
        row = (await self.postgres_session.execute(statement)).scalar_one_or_none()
        if row is None:
            return ProjectNotFoundError(id=project.id)

        return Project.model_validate(row, from_attributes=True)

    async def delete_project(self, project_id: int) -> Project | ProjectNotFoundError:
        statement = delete(ProjectTable).where(ProjectTable.id == project_id).returning(ProjectTable)
        row = (await self.postgres_session.execute(statement)).scalar_one_or_none()
        if row is None:
            return ProjectNotFoundError(id=project_id)

        return Project.model_validate(row, from_attributes=True)
