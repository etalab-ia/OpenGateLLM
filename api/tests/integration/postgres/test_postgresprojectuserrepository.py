import pytest
from sqlalchemy import select

from api.domain.project.entities import ProjectUser, ProjectUserRole
from api.domain.project.errors import ProjectNotFoundError, ProjectUserAlreadyExistsError, ProjectUserNotFoundError
from api.domain.user.errors import UserNotFoundError
from api.infrastructure.postgres import PostgresProjectUserRepository
from api.infrastructure.postgres.models import ProjectUser as ProjectUserTable
from api.tests.integration.factories.sql import OrganizationSQLFactory, ProjectSQLFactory, ProjectUserSQLFactory, UserSQLFactory

UNKNOWN_PROJECT_ID = 999_999
UNKNOWN_USER_ID = 999_999


@pytest.fixture
def repository(db_session) -> PostgresProjectUserRepository:
    return PostgresProjectUserRepository(postgres_session=db_session)


@pytest.mark.asyncio(loop_scope="session")
class TestAddProjectUser:
    @pytest.mark.parametrize("role", list(ProjectUserRole))
    async def test_should_persist_and_return_the_project_user_with_its_role(self, repository, db_session, role):
        # Arrange
        project = ProjectSQLFactory()
        user = UserSQLFactory(organization=project.organization)
        await db_session.flush()

        # Act
        result = await repository.add_project_user(project_id=project.id, user_id=user.id, role=role)

        # Assert
        stored = await db_session.scalar(
            select(ProjectUserTable).where(ProjectUserTable.project_id == project.id, ProjectUserTable.user_id == user.id)
        )
        assert result == ProjectUser(project_id=project.id, user_id=user.id, role=role, created=stored.created)

    async def test_should_return_project_not_found_when_the_project_is_unknown(self, repository, db_session):
        # Arrange
        user = UserSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.add_project_user(project_id=UNKNOWN_PROJECT_ID, user_id=user.id, role=ProjectUserRole.USER)

        # Assert
        assert result == ProjectNotFoundError(id=UNKNOWN_PROJECT_ID)

    async def test_should_return_user_not_found_when_the_user_is_unknown(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.add_project_user(project_id=project.id, user_id=UNKNOWN_USER_ID, role=ProjectUserRole.USER)

        # Assert
        assert result == UserNotFoundError(id=UNKNOWN_USER_ID)

    async def test_should_return_already_exists_when_the_user_is_already_in_the_project(self, repository, db_session):
        # Arrange
        project_user = ProjectUserSQLFactory(role=ProjectUserRole.USER)
        await db_session.flush()

        # Act
        result = await repository.add_project_user(project_id=project_user.project_id, user_id=project_user.user_id, role=ProjectUserRole.ADMIN)

        # Assert
        assert result == ProjectUserAlreadyExistsError(project_id=project_user.project_id, user_id=project_user.user_id)


@pytest.mark.asyncio(loop_scope="session")
class TestGetProjectUser:
    async def test_should_return_the_project_user_with_its_role(self, repository, db_session):
        # Arrange
        project_user = ProjectUserSQLFactory(role=ProjectUserRole.ADMIN)
        await db_session.flush()

        # Act
        result = await repository.get_project_user(project_id=project_user.project_id, user_id=project_user.user_id)

        # Assert
        assert result == ProjectUser(
            project_id=project_user.project_id, user_id=project_user.user_id, role=ProjectUserRole.ADMIN, created=project_user.created
        )

    async def test_should_return_project_user_not_found_when_the_user_is_not_in_the_project(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.get_project_user(project_id=project.id, user_id=UNKNOWN_USER_ID)

        # Assert
        assert result == ProjectUserNotFoundError(project_id=project.id, user_id=UNKNOWN_USER_ID)


@pytest.mark.asyncio(loop_scope="session")
class TestUpdateProjectUser:
    async def test_should_persist_and_return_the_new_role(self, repository, db_session):
        # Arrange
        project_user = ProjectUserSQLFactory(role=ProjectUserRole.USER)
        await db_session.flush()
        loaded = await repository.get_project_user(project_id=project_user.project_id, user_id=project_user.user_id)

        # Act
        result = await repository.update_project_user(project_user=loaded.with_role(ProjectUserRole.ADMIN))

        # Assert
        assert result == loaded.with_role(ProjectUserRole.ADMIN)
        stored = await db_session.scalar(
            select(ProjectUserTable).where(ProjectUserTable.project_id == project_user.project_id, ProjectUserTable.user_id == project_user.user_id)
        )
        assert stored.role == ProjectUserRole.ADMIN

    async def test_should_return_project_user_not_found_when_the_user_is_not_in_the_project(self, repository, db_session):
        # Arrange
        project_user = ProjectUserSQLFactory()
        await db_session.flush()
        loaded = await repository.get_project_user(project_id=project_user.project_id, user_id=project_user.user_id)

        # Act
        result = await repository.update_project_user(project_user=loaded.model_copy(update={"user_id": UNKNOWN_USER_ID}))

        # Assert
        assert result == ProjectUserNotFoundError(project_id=project_user.project_id, user_id=UNKNOWN_USER_ID)


@pytest.mark.asyncio(loop_scope="session")
class TestDeleteProjectUser:
    async def test_should_delete_and_return_only_this_project_user(self, repository, db_session):
        # Arrange
        project_user = ProjectUserSQLFactory(role=ProjectUserRole.ADMIN)
        other_project_user = ProjectUserSQLFactory(project=project_user.project)
        await db_session.flush()

        # Act
        result = await repository.delete_project_user(project_id=project_user.project_id, user_id=project_user.user_id)

        # Assert
        assert result == ProjectUser(
            project_id=project_user.project_id, user_id=project_user.user_id, role=ProjectUserRole.ADMIN, created=project_user.created
        )
        remaining = await db_session.scalars(select(ProjectUserTable.user_id).where(ProjectUserTable.project_id == project_user.project_id))
        assert list(remaining) == [other_project_user.user_id]

    async def test_should_return_project_user_not_found_when_the_user_is_not_in_the_project(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.delete_project_user(project_id=project.id, user_id=UNKNOWN_USER_ID)

        # Assert
        assert result == ProjectUserNotFoundError(project_id=project.id, user_id=UNKNOWN_USER_ID)


@pytest.mark.asyncio(loop_scope="session")
class TestDeleteProjectUsers:
    async def test_should_delete_and_return_only_the_users_of_the_project(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory()
        admin = ProjectUserSQLFactory(project=project, role=ProjectUserRole.ADMIN)
        user = ProjectUserSQLFactory(project=project, role=ProjectUserRole.USER)
        other_project_user = ProjectUserSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.delete_project_users(project_id=project.id)

        # Assert
        assert sorted((project_user.user_id, project_user.role) for project_user in result) == sorted(
            [(admin.user_id, ProjectUserRole.ADMIN), (user.user_id, ProjectUserRole.USER)]
        )
        remaining = await db_session.scalars(select(ProjectUserTable.user_id))
        assert list(remaining) == [other_project_user.user_id]

    async def test_should_return_an_empty_list_when_the_project_has_no_user(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.delete_project_users(project_id=project.id)

        # Assert
        assert result == []


@pytest.mark.asyncio(loop_scope="session")
class TestGetProjectUsersPage:
    async def test_should_list_only_the_users_of_the_project_with_their_role(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory()
        admin = ProjectUserSQLFactory(project=project, role=ProjectUserRole.ADMIN)
        user = ProjectUserSQLFactory(project=project, role=ProjectUserRole.USER)
        ProjectUserSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.get_project_users_page(project_id=project.id, limit=10, offset=0)

        # Assert
        assert result.total == 2
        assert result.data == [
            ProjectUser(project_id=project.id, user_id=admin.user_id, role=ProjectUserRole.ADMIN, created=admin.created),
            ProjectUser(project_id=project.id, user_id=user.user_id, role=ProjectUserRole.USER, created=user.created),
        ]

    async def test_should_return_the_requested_page_with_the_total(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory()
        project_users = ProjectUserSQLFactory.create_batch(3, project=project)
        await db_session.flush()

        # Act
        result = await repository.get_project_users_page(project_id=project.id, limit=2, offset=1)

        # Assert
        assert result.total == 3
        assert [project_user.user_id for project_user in result.data] == [project_user.user_id for project_user in project_users[1:]]

    async def test_should_return_the_total_when_the_offset_is_past_the_last_project_user(self, repository, db_session):
        # Arrange
        project = ProjectSQLFactory()
        ProjectUserSQLFactory.create_batch(2, project=project)
        await db_session.flush()

        # Act
        result = await repository.get_project_users_page(project_id=project.id, limit=10, offset=5)

        # Assert
        assert result.total == 2
        assert result.data == []


@pytest.mark.asyncio(loop_scope="session")
class TestRemoveUserFromOrganizationProjects:
    async def test_should_remove_and_return_only_the_user_s_memberships_in_the_organization_projects(self, repository, db_session):
        # Arrange
        organization = OrganizationSQLFactory()
        user = UserSQLFactory(organization=organization)
        administered_project = ProjectSQLFactory(organization=organization)
        used_project = ProjectSQLFactory(organization=organization)
        ProjectUserSQLFactory(project=administered_project, user=user, role=ProjectUserRole.ADMIN)
        ProjectUserSQLFactory(project=used_project, user=user, role=ProjectUserRole.USER)
        other_user_membership = ProjectUserSQLFactory(project=used_project)
        other_organization_membership = ProjectUserSQLFactory(user=user)
        await db_session.flush()

        # Act
        result = await repository.remove_user_from_organization_projects(user_id=user.id, organization_id=organization.id)

        # Assert
        assert sorted((project_user.project_id, project_user.role) for project_user in result) == sorted(
            [(administered_project.id, ProjectUserRole.ADMIN), (used_project.id, ProjectUserRole.USER)]
        )
        remaining = (await db_session.execute(select(ProjectUserTable.project_id, ProjectUserTable.user_id))).all()
        assert sorted(remaining) == sorted(
            [
                (other_user_membership.project_id, other_user_membership.user_id),
                (other_organization_membership.project_id, other_organization_membership.user_id),
            ]
        )

    async def test_should_return_an_empty_list_when_the_user_is_in_no_project_of_the_organization(self, repository, db_session):
        # Arrange
        user = UserSQLFactory()
        await db_session.flush()

        # Act
        result = await repository.remove_user_from_organization_projects(user_id=user.id, organization_id=user.organization_id)

        # Assert
        assert result == []
