import datetime as dt
from typing import Any, Optional

from sqlalchemy import CheckConstraint, DateTime, Enum, ForeignKey, Index, MetaData, UniqueConstraint, false, func, text
from sqlalchemy.orm import Mapped, declarative_base, mapped_column, relationship
from sqlalchemy.types import JSON

from api.domain.project.entities import ProjectUserRole
from api.domain.provider.entities import HostingZone, ProviderType
from api.domain.role.entities import PermissionType
from api.domain.router.entities import RouterType
from api.domain.user.entities import DEFAULT_USER_PRIORITY, HIGHEST_USER_PRIORITY, LOWEST_USER_PRIORITY
from api.infrastructure.configuration import DEFAULT_TIMEOUT

Base = declarative_base(
    metadata=MetaData(
        naming_convention={
            "ix": "ix_%(column_0_label)s",
            "uq": "%(table_name)s_%(column_0_name)s_key",
            "fk": "%(table_name)s_%(column_0_name)s_fkey",
            "pk": "%(table_name)s_pkey",
        }
    )
)

UtcDateTime = DateTime(timezone=True)


class Usage(Base):
    __tablename__ = "usage"

    id: Mapped[int] = mapped_column(primary_key=True)
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())

    # foreign keys
    user_id: Mapped[int | None] = mapped_column(ForeignKey(column="user.id", ondelete="SET NULL"), index=True)
    key_id: Mapped[int | None] = mapped_column(ForeignKey(column="key.id", ondelete="SET NULL"), index=True)
    router_id: Mapped[int | None] = mapped_column(ForeignKey(column="router.id", ondelete="SET NULL"), index=True)
    provider_id: Mapped[int | None] = mapped_column(ForeignKey(column="provider.id", ondelete="SET NULL"), index=True)

    # identifiers (useful for historical analysis when foreign keys are deleted)
    user_email: Mapped[str | None]
    key_name: Mapped[str | None]
    router_name: Mapped[str | None]
    provider_model_name: Mapped[str | None]

    # request
    request_id: Mapped[str | None] = mapped_column(index=True)
    endpoint: Mapped[str]

    # metrics
    latency: Mapped[int | None]
    ttft: Mapped[int | None]

    # response
    status: Mapped[int | None]
    prompt_tokens: Mapped[int | None]
    completion_tokens: Mapped[float | None]
    total_tokens: Mapped[int | None]
    cost: Mapped[float | None]
    kwh: Mapped[float | None]
    kgco2eq: Mapped[float | None]

    user: Mapped["User"] = relationship(back_populates="usage")
    key: Mapped[Optional["Key"]] = relationship(back_populates="usage")
    router: Mapped[Optional["Router"]] = relationship(back_populates="usage")
    provider: Mapped[Optional["Provider"]] = relationship(back_populates="usage")


class Role(Base):
    __tablename__ = "role"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True, index=True)
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())
    updated: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now(), onupdate=func.now())

    user: Mapped[list["User"]] = relationship(back_populates="role", passive_deletes=True)
    permissions: Mapped[list["Permission"]] = relationship(back_populates="role", cascade="all, delete-orphan", passive_deletes=True)


class Permission(Base):
    __tablename__ = "permission"

    id: Mapped[int] = mapped_column(primary_key=True)
    role_id: Mapped[int] = mapped_column(ForeignKey(column="role.id", ondelete="CASCADE"))
    permission: Mapped[PermissionType]
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())

    role: Mapped["Role"] = relationship(back_populates="permissions")

    __table_args__ = (UniqueConstraint("role_id", "permission", name="unique_permission_per_role"),)


class Plan(Base):
    __tablename__ = "plan"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(unique=True, index=True)
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())
    updated: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now(), onupdate=func.now())

    policies: Mapped[list["PlanPolicy"]] = relationship(
        back_populates="plan", cascade="all, delete-orphan", passive_deletes=True, order_by="PlanPolicy.id"
    )
    user: Mapped[list["User"]] = relationship(back_populates="plan", passive_deletes=True)


class PlanPolicy(Base):
    __tablename__ = "plan_policy"

    id: Mapped[int] = mapped_column(primary_key=True)
    plan_id: Mapped[int] = mapped_column(ForeignKey(column="plan.id", ondelete="CASCADE"))
    router_id: Mapped[int] = mapped_column(ForeignKey(column="router.id", ondelete="CASCADE"))
    tpm: Mapped[int | None]
    tpd: Mapped[int | None]
    rpm: Mapped[int | None]
    rpd: Mapped[int | None]
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())

    plan: Mapped["Plan"] = relationship(back_populates="policies")
    router: Mapped["Router"] = relationship(back_populates="plan_policy")

    __table_args__ = (UniqueConstraint("plan_id", "router_id", name="unique_policy_per_plan_and_router"),)


class User(Base):
    __tablename__ = "user"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    email: Mapped[str] = mapped_column(index=True, unique=True)
    password: Mapped[str | None]
    name: Mapped[str | None]
    sub: Mapped[str | None]
    iss: Mapped[str | None]
    claims: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=True)
    role_id: Mapped[int] = mapped_column(ForeignKey(column="role.id", ondelete="RESTRICT"))
    plan_id: Mapped[int] = mapped_column(ForeignKey(column="plan.id", ondelete="RESTRICT"))
    organization_id: Mapped[int] = mapped_column(ForeignKey(column="organization.id", ondelete="RESTRICT"))
    expires: Mapped[dt.datetime | None] = mapped_column(UtcDateTime)
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())
    updated: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now(), onupdate=func.now())
    priority: Mapped[int] = mapped_column(default=DEFAULT_USER_PRIORITY, server_default=str(DEFAULT_USER_PRIORITY))

    usage: Mapped[list["Usage"]] = relationship(back_populates="user", passive_deletes=True)
    key: Mapped[list["Key"]] = relationship(back_populates="user", cascade="all, delete-orphan", passive_deletes=True)
    role: Mapped["Role"] = relationship(back_populates="user", passive_deletes=True)
    plan: Mapped["Plan"] = relationship(back_populates="user", passive_deletes=True)
    organization: Mapped["Organization"] = relationship(back_populates="user", passive_deletes=True)
    router: Mapped[list["Router"]] = relationship(back_populates="user", passive_deletes=True)
    provider: Mapped[list["Provider"]] = relationship(back_populates="user", passive_deletes=True)

    __table_args__ = (
        UniqueConstraint("sub", "iss", name="unique_user_sub_iss"),
        UniqueConstraint("id", "organization_id", name="unique_user_id_organization_id"),
        CheckConstraint(f"priority BETWEEN {HIGHEST_USER_PRIORITY} AND {LOWEST_USER_PRIORITY}", name="user_priority_check"),
    )


class Key(Base):
    __tablename__ = "key"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(column="user.id", ondelete="CASCADE"))
    name: Mapped[str | None]
    value: Mapped[str | None]
    expires: Mapped[dt.datetime | None] = mapped_column(UtcDateTime)
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())
    revoked: Mapped[bool] = mapped_column(default=False, server_default=false())

    user: Mapped["User"] = relationship(back_populates="key")
    usage: Mapped[list["Usage"]] = relationship(back_populates="key", passive_deletes=True)


class Organization(Base):
    __tablename__ = "organization"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    name: Mapped[str] = mapped_column(unique=True)
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())
    updated: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now(), onupdate=func.now())

    user: Mapped[list["User"]] = relationship(back_populates="organization", passive_deletes=True)


class Project(Base):
    __tablename__ = "project"
    __table_args__ = (Index("only_one_default_project_per_organization", "organization_id", unique=True, postgresql_where=text('"default"')),)

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str]
    organization_id: Mapped[int] = mapped_column(ForeignKey(column="organization.id", ondelete="CASCADE"), index=True)
    default: Mapped[bool] = mapped_column(default=False, server_default=false())
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())
    updated: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now(), onupdate=func.now())

    organization: Mapped["Organization"] = relationship(passive_deletes=True)


class ProjectUser(Base):
    __tablename__ = "project_user"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="unique_project_user"),)

    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey(column="project.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey(column="user.id", ondelete="CASCADE"), index=True)
    role: Mapped[ProjectUserRole]
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())

    project: Mapped["Project"] = relationship(passive_deletes=True)
    user: Mapped["User"] = relationship(passive_deletes=True)


class Router(Base):
    __tablename__ = "router"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey(column="user.id", ondelete="RESTRICT"))
    name: Mapped[str] = mapped_column(unique=True)
    type: Mapped[RouterType]
    # No longer read nor written: the strategy is inferred from the providers' qos_limit. Kept, with a default, for the
    # release still running during a rolling deployment, which reads it on every router; dropped in a later release.
    load_balancing_strategy: Mapped[str] = mapped_column(Enum("SHUFFLE", "LEAST_BUSY", name="routerloadbalancingstrategy"), server_default="SHUFFLE")
    # No longer read nor written: replaced by qos_max_wait_seconds. Kept for the release still running during a rolling
    # deployment, which reads it on every router; dropped in a later release.
    qos_retries_before_reject: Mapped[int | None]
    qos_max_wait_seconds: Mapped[float | None]
    cost_prompt_tokens: Mapped[float] = mapped_column(default=0.0)
    cost_completion_tokens: Mapped[float] = mapped_column(default=0.0)
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())
    updated: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now(), onupdate=func.now())

    user: Mapped["User"] = relationship(back_populates="router")
    alias: Mapped[list["RouterAlias"]] = relationship(
        back_populates="router", cascade="all, delete-orphan", passive_deletes=True, order_by="RouterAlias.id"
    )
    provider: Mapped[list["Provider"]] = relationship(
        back_populates="router", cascade="all, delete-orphan", passive_deletes=True, order_by="Provider.id"
    )
    plan_policy: Mapped[list["PlanPolicy"]] = relationship(back_populates="router", cascade="all, delete-orphan", passive_deletes=True)
    usage: Mapped[list["Usage"]] = relationship(back_populates="router", passive_deletes=True)


class RouterAlias(Base):
    __tablename__ = "router_alias"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    router_id: Mapped[int] = mapped_column(ForeignKey(column="router.id", ondelete="CASCADE"))
    value: Mapped[str] = mapped_column(unique=True)

    router: Mapped["Router"] = relationship(back_populates="alias")


class Provider(Base):
    __tablename__ = "provider"

    id: Mapped[int] = mapped_column(primary_key=True, index=True)
    router_id: Mapped[int] = mapped_column(ForeignKey(column="router.id", ondelete="CASCADE"))
    user_id: Mapped[int] = mapped_column(ForeignKey(column="user.id", ondelete="RESTRICT"))
    type: Mapped[ProviderType]
    url: Mapped[str]
    key: Mapped[str | None]
    basic_auth: Mapped[dict[str, str] | None] = mapped_column(JSON, nullable=True)
    timeout: Mapped[int] = mapped_column(default=DEFAULT_TIMEOUT)
    qos_limit: Mapped[int | None]
    model_name: Mapped[str]
    model_hosting_zone: Mapped[HostingZone | None]
    model_total_params: Mapped[int] = mapped_column(default=0)
    model_active_params: Mapped[int] = mapped_column(default=0)
    max_context_length: Mapped[int | None]
    vector_size: Mapped[int | None]
    created: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now())
    updated: Mapped[dt.datetime] = mapped_column(UtcDateTime, insert_default=func.now(), onupdate=func.now())

    router: Mapped["Router"] = relationship(back_populates="provider")
    user: Mapped["User"] = relationship(back_populates="provider")
    usage: Mapped[list["Usage"]] = relationship(back_populates="provider", passive_deletes=True)

    __table_args__ = (UniqueConstraint("router_id", "url", "model_name", name="unique_provider_router_id_url_model_name"),)
