from collections.abc import Iterator
from pathlib import Path

from alembic import command
from alembic.config import Config
from alembic.script import ScriptDirectory
import pytest
from sqlalchemy import Engine, create_engine, func, make_url, select, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool
import yaml

from api.infrastructure.postgres.models import Base
from api.tests.integration.factories.sql import (
    KeySQLFactory,
    PlanPolicySQLFactory,
    PlanSQLFactory,
    ProjectSQLFactory,
    ProjectUserSQLFactory,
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


def test_should_add_every_user_to_the_default_project_of_their_organization_and_keep_its_admins(alembic_config, empty_database):
    # Arrange
    command.upgrade(alembic_config, "3106f9c56770")
    with empty_database.begin() as connection:
        role_id = connection.execute(text("INSERT INTO role (name, created, updated) VALUES ('role', now(), now()) RETURNING id")).scalar_one()
        plan_id = connection.execute(text("INSERT INTO plan (name, created, updated) VALUES ('plan', now(), now()) RETURNING id")).scalar_one()
        organization_id = connection.execute(
            text("INSERT INTO organization (name, created, updated) VALUES ('organization', now(), now()) RETURNING id")
        ).scalar_one()
        default_project_id, other_project_id = connection.execute(
            text(
                'INSERT INTO project (name, organization_id, "default", created, updated) '
                "VALUES ('default', :organization_id, true, now(), now()), ('other', :organization_id, false, now(), now()) RETURNING id"
            ),
            {"organization_id": organization_id},
        ).scalars()
        outsider_id, admin_id, member_of_other_project_id = connection.execute(
            text(
                'INSERT INTO "user" (email, role_id, plan_id, organization_id, created, updated) '
                "SELECT email, :role_id, :plan_id, :organization_id, now(), now() FROM unnest(ARRAY['outsider@test.com', 'admin@test.com', 'member@test.com']) AS email "
                "RETURNING id"
            ),
            {"role_id": role_id, "plan_id": plan_id, "organization_id": organization_id},
        ).scalars()
        connection.execute(
            text(
                "INSERT INTO project_user (project_id, user_id, role, created) "
                "VALUES (:default_project_id, :admin_id, 'ADMIN', now()), (:other_project_id, :member_id, 'USER', now())"
            ),
            {"default_project_id": default_project_id, "admin_id": admin_id, "other_project_id": other_project_id, "member_id": member_of_other_project_id},
        )

    # Act
    command.upgrade(alembic_config, "cfc3d8ee2536")

    # Assert
    with empty_database.connect() as connection:
        project_users = connection.execute(
            text("SELECT project_id, user_id, role::text FROM project_user WHERE user_id = ANY(:user_ids)"),
            {"user_ids": [outsider_id, admin_id, member_of_other_project_id]},
        ).all()
    assert sorted(project_users) == sorted(
        [
            (default_project_id, outsider_id, "USER"),
            (default_project_id, admin_id, "ADMIN"),
            (default_project_id, member_of_other_project_id, "USER"),
            (other_project_id, member_of_other_project_id, "USER"),
        ]
    )


def test_should_give_every_user_the_plan_of_their_role_when_upgrading(alembic_config, empty_database):
    # Arrange
    command.upgrade(alembic_config, "80875d6c87ca")
    with empty_database.begin() as connection:
        existing_plan_id = connection.execute(text("INSERT INTO plan (name, created, updated) VALUES ('role_c', now(), now()) RETURNING id")).scalar()
        organization_id = connection.execute(
            text("INSERT INTO organization (name, created, updated) VALUES ('org', now(), now()) RETURNING id")
        ).scalar()
        role_a, role_b, role_c = (
            connection.execute(text("INSERT INTO role (name, created, updated) VALUES (:name, now(), now()) RETURNING id"), {"name": name}).scalar()
            for name in ("role_a", "role_b", "role_c")
        )
        user_id = connection.execute(
            text("INSERT INTO \"user\" (email, role_id, organization_id, priority) VALUES ('owner@test', :role, :org, 0) RETURNING id"),
            {"role": role_a, "org": organization_id},
        ).scalar()
        router_1, router_2 = (
            connection.execute(
                text(
                    "INSERT INTO router (user_id, name, type, cost_prompt_tokens, cost_completion_tokens, created, updated) VALUES (:user, :name, 'TEXT_GENERATION', 0, 0, now(), now()) RETURNING id"
                ),
                {"user": user_id, "name": name},
            ).scalar()
            for name in ("router_1", "router_2")
        )
        connection.execute(
            text('INSERT INTO "limit" (role_id, router_id, type, value, created) VALUES (:role, :router, :type, :value, now())'),
            [
                {"role": role_a, "router": router_1, "type": "TPM", "value": 100},
                {"role": role_a, "router": router_1, "type": "RPM", "value": 10},
                {"role": role_a, "router": router_2, "type": "TPD", "value": 1000},
                {"role": role_a, "router": router_2, "type": "RPM", "value": None},
            ],
        )
        for user_email, role in (("a1@test", role_a), ("a2@test", role_a), ("b@test", role_b), ("c@test", role_c)):
            connection.execute(
                text('INSERT INTO "user" (email, role_id, organization_id, priority) VALUES (:email, :role, :org, 0)'),
                {"email": user_email, "role": role, "org": organization_id},
            )

    # Act
    command.upgrade(alembic_config, "7f4b2d9c6e13")

    # Assert
    with empty_database.begin() as connection:
        plans = connection.execute(text("SELECT name, id FROM plan ORDER BY name")).all()
        next_plan_id = connection.execute(text("INSERT INTO plan (name, created, updated) VALUES ('after', now(), now()) RETURNING id")).scalar()
        policies = connection.execute(
            text(
                "SELECT plan.name, r.name, pp.tpm, pp.tpd, pp.rpm, pp.rpd FROM plan_policy pp "
                "JOIN plan ON plan.id = pp.plan_id JOIN router r ON r.id = pp.router_id ORDER BY plan.name, r.name"
            )
        ).all()
        user_plans = connection.execute(
            text(
                'SELECT u.email, plan.name, role.name FROM "user" u JOIN plan ON plan.id = u.plan_id JOIN role ON role.id = u.role_id ORDER BY u.email'
            )
        ).all()
        is_nullable = connection.execute(
            text("SELECT is_nullable FROM information_schema.columns WHERE table_name = 'user' AND column_name = 'plan_id'")
        ).scalar()

    assert existing_plan_id == role_a
    assert plans == [("role_a", role_c + 1), ("role_b", role_b), ("role_c", existing_plan_id)]
    assert next_plan_id == role_c + 2
    assert policies == [("role_a", "router_1", 100, None, 10, 0), ("role_a", "router_2", None, 1000, None, 0)]
    assert all(plan_name == role_name for _, plan_name, role_name in user_plans)
    assert len(user_plans) == 5
    assert is_nullable == "NO"


def test_should_bound_the_priority_and_reset_it_when_users_already_have_one(alembic_config, empty_database):
    # Arrange
    command.upgrade(alembic_config, "ec25b02dc103")
    with empty_database.begin() as connection:
        role_id, plan_id, organization_id = (
            connection.execute(text(f"INSERT INTO {table} (name, created, updated) VALUES ('test', now(), now()) RETURNING id")).scalar()
            for table in ("role", "plan", "organization")
        )
    references = {"role": role_id, "plan": plan_id, "org": organization_id}
    insert_with_priority = text(
        'INSERT INTO "user" (email, role_id, plan_id, organization_id, priority) VALUES (:email, :role, :plan, :org, :priority)'
    )
    insert_without_priority = text('INSERT INTO "user" (email, role_id, plan_id, organization_id) VALUES (:email, :role, :plan, :org)')
    with empty_database.begin() as connection:
        connection.execute(insert_with_priority, {"email": "old-default@test", "priority": 0, **references})
        connection.execute(insert_with_priority, {"email": "old-chosen@test", "priority": 12, **references})

    # Act
    command.upgrade(alembic_config, "b4d17c9e2f60")

    # Assert
    with empty_database.begin() as connection:
        connection.execute(insert_without_priority, {"email": "new@test", **references})
        priorities = dict(connection.execute(text('SELECT email, priority FROM "user"')).all())
    assert priorities == {"old-default@test": 5, "old-chosen@test": 5, "new@test": 5}

    for out_of_range_priority in (0, 11):
        with pytest.raises(IntegrityError, match="user_priority_check"), empty_database.begin() as connection:
            connection.execute(insert_with_priority, {"email": "rejected@test", "priority": out_of_range_priority, **references})

def test_should_refill_the_role_limits_from_the_plan_named_like_the_role_when_dropping_the_limit_table_is_rolled_back(alembic_config, empty_database):
    # Arrange
    command.upgrade(alembic_config, "7f4b2d9c6e13")
    with Session(empty_database) as session, bind_sql_factories(session):
        router = RouterSQLFactory(name="router_1")
        role_id = session.scalar(text("INSERT INTO role (name) VALUES ('role_a') RETURNING id"))
        PlanPolicySQLFactory(plan=PlanSQLFactory(name="role_a"), router=router, tpm=100, tpd=None, rpm=10, rpd=0)
        PlanPolicySQLFactory(plan=PlanSQLFactory(name="not_a_role"), router=router)
        session.commit()

    # Act
    command.downgrade(alembic_config, "b4d17c9e2f60")

    # Assert
    with empty_database.connect() as connection:
        limits = connection.execute(
            text('SELECT l.role_id, r.name, l.type::text, l.value FROM "limit" l JOIN router r ON r.id = l.router_id ORDER BY l.type')
        ).all()

    assert limits == [
        (role_id, "router_1", "TPM", 100),
        (role_id, "router_1", "TPD", None),
        (role_id, "router_1", "RPM", 10),
        (role_id, "router_1", "RPD", 0),
    ]


def test_should_give_a_role_without_permissions_to_the_users_without_one_when_the_nullable_role_is_rolled_back(alembic_config, empty_database):
    # Arrange
    command.upgrade(alembic_config, "7f4b2d9c6e13")
    with Session(empty_database) as session, bind_sql_factories(session):
        UserSQLFactory(email="with-role@test")
        UserSQLFactory(email="without-role@test")
        session.execute(text("INSERT INTO role (name) VALUES ('role_a')"))
        session.execute(text("UPDATE \"user\" SET role_id = (SELECT id FROM role) WHERE email = 'with-role@test'"))
        session.commit()

    # Act
    command.downgrade(alembic_config, "cfc3d8ee2536")

    # Assert
    with empty_database.connect() as connection:
        roles = dict(connection.execute(text('SELECT u.email, role.name FROM "user" u JOIN role ON role.id = u.role_id')).all())
        permissions = connection.execute(text("SELECT count(*) FROM permission")).scalar()
    assert roles == {"with-role@test": "role_a", "without-role@test": "without_role"}
    assert permissions == 0


def test_should_give_every_user_one_role_without_permissions_when_dropping_the_roles_is_rolled_back(alembic_config, empty_database):
    # Arrange
    command.upgrade(alembic_config, "7f4b2d9c6e13")
    with Session(empty_database) as session, bind_sql_factories(session):
        UserSQLFactory(email="admin@test")
        UserSQLFactory(email="without-role@test")
        role_id = session.scalar(text("INSERT INTO role (name) VALUES ('admin') RETURNING id"))
        session.execute(text("INSERT INTO permission (role_id, permission) VALUES (:role, 'ADMIN'), (:role, 'READ_METRIC')"), {"role": role_id})
        session.execute(text("UPDATE \"user\" SET role_id = :role WHERE email = 'admin@test'"), {"role": role_id})
        session.commit()
    command.upgrade(alembic_config, "c4a81e6f0b27")

    # Act
    command.downgrade(alembic_config, "7f4b2d9c6e13")

    # Assert
    with empty_database.connect() as connection:
        roles = dict(connection.execute(text('SELECT u.email, role.name FROM "user" u JOIN role ON role.id = u.role_id')).all())
        permissions = connection.execute(text("SELECT count(*) FROM permission")).scalar()
    assert roles == {"admin@test": "without_role", "without-role@test": "without_role"}
    assert permissions == 0

    command.upgrade(alembic_config, "c4a81e6f0b27")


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
        ProjectUserSQLFactory(project=ProjectSQLFactory(organization=user.organization), user=user)
        PlanPolicySQLFactory(plan=PlanSQLFactory(), router=router)
        UsageSQLFactory(user=user, key_id=key.id, router_id=router.id, provider_id=provider.id)
        session.commit()

        empty_tables = [table.name for table in Base.metadata.sorted_tables if session.scalar(select(func.count()).select_from(table)) == 0]

    assert not empty_tables, f"Add a row to these tables, their migrations meet no data here: {empty_tables}"
