from datetime import UTC, datetime

from api.domain.project.entities import Project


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
