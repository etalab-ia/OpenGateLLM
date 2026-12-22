from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql import func

from api.domain.plan.entities import PlanPolicy
from api.domain.user import AuthenticatedUserQuery
from api.domain.user.errors import UserNotFoundError
from api.domain.user.views import AuthenticatedUserView
from api.infrastructure.postgres.models import Permission as PermissionTable
from api.infrastructure.postgres.models import PlanPolicy as PlanPolicyTable
from api.infrastructure.postgres.models import User as UserTable


class PostgresAuthenticatedUserQuery(AuthenticatedUserQuery):
    def __init__(self, postgres_session: AsyncSession):
        self.postgres_session = postgres_session

    async def get_user_by_id(self, user_id: int) -> AuthenticatedUserView | UserNotFoundError:
        statement = self._build_statement()
        statement = statement.where(UserTable.id == user_id)

        result = await self.postgres_session.execute(statement=statement)
        row = result.one_or_none()
        if row is None:
            return UserNotFoundError(id=user_id)

        return self._row_to_view(row)

    async def get_user_by_email(self, email: str) -> AuthenticatedUserView | UserNotFoundError:
        statement = self._build_statement()
        statement = statement.where(UserTable.email == email)

        result = await self.postgres_session.execute(statement=statement)
        row = result.one_or_none()
        if row is None:
            return UserNotFoundError(email=email)

        return self._row_to_view(row)

    @staticmethod
    def _build_statement() -> Select:
        permissions_subquery = (
            select(func.array_agg(PermissionTable.permission))
            .where(PermissionTable.role_id == UserTable.role_id)
            .correlate(UserTable)
            .scalar_subquery()
            .label("permissions")
        )

        policies_subquery = (
            select(
                func.json_agg(
                    func.json_build_object(
                        "router_id",
                        PlanPolicyTable.router_id,
                        "tpm",
                        PlanPolicyTable.tpm,
                        "tpd",
                        PlanPolicyTable.tpd,
                        "rpm",
                        PlanPolicyTable.rpm,
                        "rpd",
                        PlanPolicyTable.rpd,
                    )
                )
            )
            .where(PlanPolicyTable.plan_id == UserTable.plan_id)
            .correlate(UserTable)
            .scalar_subquery()
            .label("policies")
        )

        statement = select(
            UserTable.id,
            UserTable.email,
            UserTable.name,
            UserTable.organization_id,
            UserTable.expires,
            UserTable.priority,
            permissions_subquery,
            policies_subquery,
        )

        return statement

    @staticmethod
    def _row_to_view(row) -> AuthenticatedUserView:
        data = dict(row._mapping)
        data["permissions"] = data.get("permissions") or []
        data["policies"] = [PlanPolicy(**policy) for policy in data.get("policies") or []]

        return AuthenticatedUserView(**data)
