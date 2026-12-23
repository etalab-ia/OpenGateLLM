from datetime import UTC, datetime

from api.domain.project.entities import Project, ProjectUser, ProjectUserRole


def test_should_replace_only_the_name_when_with_name_called():
    # Arrange
    project = Project(
        id=1,
        name="old",
        organization_id=2,
        default=True,
        created=datetime(2030, 1, 1, tzinfo=UTC),
        updated=datetime(2030, 1, 1, tzinfo=UTC),
    )

    # Act
    renamed = project.with_name("new")

    # Assert
    assert renamed == project.model_copy(update={"name": "new"})
    assert project.name == "old"


def test_should_replace_only_the_role_when_with_role_called():
    # Arrange
    project_user = ProjectUser(project_id=1, user_id=2, role=ProjectUserRole.USER, created=datetime(2030, 1, 1, tzinfo=UTC))

    # Act
    promoted = project_user.with_role(ProjectUserRole.ADMIN)

    # Assert
    assert promoted == project_user.model_copy(update={"role": ProjectUserRole.ADMIN})
    assert project_user.role == ProjectUserRole.USER
