import pytest
from sqlalchemy import delete, select

from api.infrastructure.postgres.models import Project as ProjectTable
from api.infrastructure.postgres.models import ProjectUser as ProjectUserTable
from api.infrastructure.postgres.models import User as UserTable
from api.tests.integration.factories.sql import ProjectUserSQLFactory


@pytest.mark.asyncio(loop_scope="session")
async def test_should_delete_the_project_users_when_their_project_is_deleted(db_session):
    # Arrange
    project_user = ProjectUserSQLFactory()
    await db_session.flush()
    project_id = project_user.project_id

    # Act
    await db_session.execute(delete(ProjectTable).where(ProjectTable.id == project_id))

    # Assert
    assert (await db_session.scalars(select(ProjectUserTable).where(ProjectUserTable.project_id == project_id))).all() == []


@pytest.mark.asyncio(loop_scope="session")
async def test_should_delete_the_project_users_when_their_user_is_deleted(db_session):
    # Arrange
    project_user = ProjectUserSQLFactory()
    await db_session.flush()
    user_id = project_user.user_id

    # Act
    await db_session.execute(delete(UserTable).where(UserTable.id == user_id))

    # Assert
    assert (await db_session.scalars(select(ProjectUserTable).where(ProjectUserTable.user_id == user_id))).all() == []
