from sqlalchemy import insert, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from api.domain.organization.errors import OrganizationNotFoundError
from api.domain.project import ProjectRepository
from api.domain.project.entities import Project
from api.domain.project.errors import ProjectNotFoundError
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

    async def get_projects(self, organization_id: int) -> list[Project]:
        statement = select(ProjectTable).where(ProjectTable.organization_id == organization_id).order_by(ProjectTable.id)
        rows = await self.postgres_session.scalars(statement)

        return [Project.model_validate(row, from_attributes=True) for row in rows]
