from collections.abc import Iterator
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import Engine, create_engine, func, make_url, select, text
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
import yaml

from api.domain.role.entities import PermissionType
from api.infrastructure.postgres.models import Base
from api.tests.integration.factories.sql import (
    KeySQLFactory,
    LimitSQLFactory,
    PermissionSQLFactory,
    PlanPolicySQLFactory,
    PlanSQLFactory,
    ProjectSQLFactory,
    ProviderSQLFactory,
    RouterAliasSQLFactory,
    RouterSQLFactory,
    UsageSQLFactory,
    UserSQLFactory,
)
from api.tests.integration.postgresfixtures import TEST_POSTGRES_URL, bind_sql_factories

REPOSITORY_ROOT = Path(__file__).parents[4]


@pytest.fixture
def alembic_config() -> Config:
    # Without a file: alembic.ini configures the logging, which would disable the loggers of the tests that run next.
    config = Config()
    config.set_main_option("script_location", str(REPOSITORY_ROOT / "api" / "alembic"))
    return config


@pytest.fixture
def empty_database(tmp_path, monkeypatch) -> Iterator[Engine]:
    test_url = make_url(TEST_POSTGRES_URL)
    database_url = test_url.set(database=f"{test_url.database}_migrations")
    maintenance_engine = create_engine(
        test_url.set(drivername="postgresql+psycopg2", database="postgres"), isolation_level="AUTOCOMMIT", poolclass=NullPool
    )
    with maintenance_engine.connect() as connection:
        connection.execute(text(f'DROP DATABASE IF EXISTS "{database_url.database}"'))
        connection.execute(text(f'CREATE DATABASE "{database_url.database}"'))

    configuration_file = tmp_path / "config.yml"
    configuration_file.write_text(yaml.safe_dump({"dependencies": {"postgres": {"url": database_url.render_as_string(hide_password=False)}}}))
    monkeypatch.setenv("CONFIG_FILE", str(configuration_file))

    yield create_engine(database_url.set(drivername="postgresql+psycopg2"), poolclass=NullPool)

    with maintenance_engine.connect() as connection:
        connection.execute(text(f'DROP DATABASE "{database_url.database}"'))


def test_should_have_a_single_head(alembic_config):
    heads = ScriptDirectory.from_config(alembic_config).get_heads()

    assert len(heads) == 1, f"Two migrations share a parent, `alembic upgrade head` would fail: {heads}"


def test_should_accept_the_edenai_provider_type_once_the_migrations_ran(alembic_config, empty_database):
    # Arrange
    command.upgrade(alembic_config, "head")

    # Act
    with empty_database.connect() as connection:
        label = connection.execute(text("SELECT 'EDENAI'::providertype")).scalar()

    # Assert
    assert label == "EDENAI"


def test_should_mark_the_oldest_project_of_each_organization_as_default(alembic_config, empty_database):
    # Arrange
    command.upgrade(alembic_config, "80875d6c87ca")
    with empty_database.begin() as connection:
        connection.execute(text("INSERT INTO organization (name, created, updated) VALUES ('first', now(), now()), ('second', now(), now())"))
        connection.execute(
            text(
                "INSERT INTO project (name, organization_id, created, updated) "
                "SELECT project.name, organization.id, project.created, project.created FROM organization, (VALUES "
                "('first', 'newer', timestamptz '2026-02-01'), ('first', 'oldest', timestamptz '2026-01-01'), "
                "('second', 'only', timestamptz '2026-03-01')) AS project (organization, name, created) "
                "WHERE organization.name = project.organization"
            )
        )

    # Act
    command.upgrade(alembic_config, "9e3c6a1d4b20")

    # Assert
    with empty_database.connect() as connection:
        projects = connection.execute(text('SELECT name, "default" FROM project')).all()
    assert sorted(projects) == [("newer", False), ("oldest", True), ("only", True)]


def test_should_give_a_default_project_to_every_organization_without_one(alembic_config, empty_database):
    # Arrange
    command.upgrade(alembic_config, "9e3c6a1d4b20")
    with empty_database.begin() as connection:
        connection.execute(
            text("INSERT INTO organization (name, created, updated) VALUES ('with project', now(), now()), ('without project', now(), now())")
        )
        connection.execute(
            text(
                'INSERT INTO project (name, organization_id, "default", created, updated) '
                "SELECT 'Existing project', id, true, now(), now() FROM organization WHERE name = 'with project'"
            )
        )

    # Act
    command.upgrade(alembic_config, "5d2b8e4f1a7c")

    # Assert
    with empty_database.connect() as connection:
        projects = connection.execute(
            text(
                'SELECT organization.name, project.name, project."default" FROM organization JOIN project ON project.organization_id = organization.id'
            )
        ).all()
    assert sorted(projects) == [
        ("default", "Default project", True),
        ("with project", "Existing project", True),
        ("without project", "Default project", True),
    ]


def test_should_match_the_models_and_downgrade_with_rows(alembic_config, empty_database):
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)

    _insert_a_row_in_every_table(empty_database)

    command.downgrade(alembic_config, "base")
    command.upgrade(alembic_config, "head")
    command.check(alembic_config)


def _insert_a_row_in_every_table(engine: Engine) -> None:
    with Session(engine) as session, bind_sql_factories(session):
        user = UserSQLFactory()
        key = KeySQLFactory(user=user)
        router = RouterSQLFactory(user=user)
        provider = ProviderSQLFactory(router=router)
        RouterAliasSQLFactory(router=router)
        ProjectSQLFactory(organization=user.organization)
        for permission in PermissionType:
            PermissionSQLFactory(role=user.role, permission=permission)
        LimitSQLFactory(role=user.role, router=router)
        PlanPolicySQLFactory(plan=PlanSQLFactory(), router=router)
        UsageSQLFactory(user=user, token_id=key.id, router_id=router.id, provider_id=provider.id)
        session.commit()

        empty_tables = [table.name for table in Base.metadata.sorted_tables if session.scalar(select(func.count()).select_from(table)) == 0]

    assert not empty_tables, f"Add a row to these tables, their migrations meet no data here: {empty_tables}"
