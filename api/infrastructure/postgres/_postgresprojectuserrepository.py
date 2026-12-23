from sqlalchemy import delete, func, insert, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from api.domain.project import ProjectUserRepository
from api.domain.project.entities import ProjectUser, ProjectUserPage, ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError, ProjectUserNotFoundError
from api.domain.user.errors import UserNotFoundError
from api.infrastructure.postgres._pagination import fetch_page_with_total
from api.infrastructure.postgres.models import Project as ProjectTable
from api.infrastructure.postgres.models import ProjectUser as ProjectUserTable


class PostgresProjectUserRepository(ProjectUserRepository):
    def __init__(self, postgres_session: AsyncSession):
        self.postgres_session = postgres_session

    async def add_project_user(
        self, project_id: int, user_id: int, role: ProjectUserRole
    ) -> ProjectUser | ProjectNotFoundError | UserNotFoundError | ProjectUserAlreadyExistsError:
        statement = insert(ProjectUserTable).values(project_id=project_id, user_id=user_id, role=role).returning(ProjectUserTable)
        try:
            result = await self.postgres_session.execute(statement)
        except IntegrityError as e:
            if "project_user_project_id_fkey" in str(e.orig):
                return ProjectNotFoundError(id=project_id)
            if "project_user_user_id_fkey" in str(e.orig):
                return UserNotFoundError(id=user_id)
            if "unique_project_user" in str(e.orig):
                return ProjectUserAlreadyExistsError(project_id=project_id, user_id=user_id)
            raise

        return ProjectUser.model_validate(result.scalar_one(), from_attributes=True)

    async def get_project_user(self, project_id: int, user_id: int) -> ProjectUser | ProjectUserNotFoundError:
        statement = select(ProjectUserTable).where(ProjectUserTable.project_id == project_id, ProjectUserTable.user_id == user_id)
        row = await self.postgres_session.scalar(statement)
        if row is None:
            return ProjectUserNotFoundError(project_id=project_id, user_id=user_id)

        return ProjectUser.model_validate(row, from_attributes=True)

    async def update_project_user(self, project_user: ProjectUser) -> ProjectUser | ProjectUserNotFoundError:
        statement = (
            update(ProjectUserTable)
            .where(ProjectUserTable.project_id == project_user.project_id, ProjectUserTable.user_id == project_user.user_id)
            .values(role=project_user.role)
            .returning(ProjectUserTable)
        )
        row = (await self.postgres_session.execute(statement)).scalar_one_or_none()
        if row is None:
            return ProjectUserNotFoundError(project_id=project_user.project_id, user_id=project_user.user_id)

        return ProjectUser.model_validate(row, from_attributes=True)

    async def delete_project_user(self, project_id: int, user_id: int) -> ProjectUser | ProjectUserNotFoundError:
        statement = (
            delete(ProjectUserTable).where(ProjectUserTable.project_id == project_id, ProjectUserTable.user_id == user_id).returning(ProjectUserTable)
        )
        row = (await self.postgres_session.execute(statement)).scalar_one_or_none()
        if row is None:
            return ProjectUserNotFoundError(project_id=project_id, user_id=user_id)

        return ProjectUser.model_validate(row, from_attributes=True)

    async def delete_project_users(self, project_id: int) -> list[ProjectUser]:
        statement = delete(ProjectUserTable).where(ProjectUserTable.project_id == project_id).returning(ProjectUserTable)
        rows = (await self.postgres_session.execute(statement)).scalars().all()

        return [ProjectUser.model_validate(row, from_attributes=True) for row in rows]

    async def get_project_users_page(self, project_id: int, limit: int, offset: int) -> ProjectUserPage:
        condition = ProjectUserTable.project_id == project_id
        project_users_query = (
            select(ProjectUserTable, func.count().over().label("total")).where(condition).order_by(ProjectUserTable.id).offset(offset).limit(limit)
        )
        count_query = select(func.count()).select_from(ProjectUserTable).where(condition)
        rows, total = await fetch_page_with_total(self.postgres_session, project_users_query, count_query)

        project_users = [ProjectUser.model_validate(row[0], from_attributes=True) for row in rows]
        return ProjectUserPage(total=total, data=project_users)

    async def remove_user_from_organization_projects(self, user_id: int, organization_id: int) -> list[ProjectUser]:
        organization_projects = select(ProjectTable.id).where(ProjectTable.organization_id == organization_id)
        statement = (
            delete(ProjectUserTable)
            .where(ProjectUserTable.user_id == user_id, ProjectUserTable.project_id.in_(organization_projects))
            .returning(ProjectUserTable)
        )
        rows = (await self.postgres_session.execute(statement)).scalars().all()

        return [ProjectUser.model_validate(row, from_attributes=True) for row in rows]
