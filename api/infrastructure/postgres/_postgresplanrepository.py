from sqlalchemy import asc, delete, desc, func, insert, select, update
from sqlalchemy.dialects.postgresql import insert as postgres_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from api.domain import SortField, SortOrder
from api.domain.plan import PlanRepository
from api.domain.plan.entities import Plan, PlanPage, PlanPolicy
from api.domain.plan.errors import PlanAlreadyExistsError, PlanHasUsersError, PlanNotFoundError
from api.domain.router.errors import RouterNotFoundError
from api.infrastructure.postgres._pagination import fetch_page_with_total
from api.infrastructure.postgres.decorators import with_lock
from api.infrastructure.postgres.models import Plan as PlanTable
from api.infrastructure.postgres.models import PlanPolicy as PlanPolicyTable
from api.infrastructure.postgres.models import Router as RouterTable


class PostgresPlanRepository(PlanRepository):
    def __init__(self, postgres_session: AsyncSession):
        self.postgres_session = postgres_session

    @staticmethod
    def _row_to_policy(row) -> PlanPolicy:
        return PlanPolicy(router_id=row.router_id, tpm=row.tpm, tpd=row.tpd, rpm=row.rpm, rpd=row.rpd)

    @staticmethod
    def _row_to_plan(row, *, policies: list[PlanPolicy] | None = None) -> Plan:
        return Plan(id=row.id, name=row.name, created=row.created, updated=row.updated, policies=policies or [])

    async def get_plans_page(
        self, limit: int = 10, offset: int = 0, sort_by: SortField = SortField.ID, sort_order: SortOrder = SortOrder.ASC
    ) -> PlanPage:
        sort_column = {SortField.ID: PlanTable.id, SortField.NAME: PlanTable.name, SortField.CREATED: PlanTable.created}[sort_by]
        order_fn = asc if sort_order == SortOrder.ASC else desc
        page_query = (
            select(PlanTable, func.count().over().label("total"))
            .options(selectinload(PlanTable.policies))
            .order_by(order_fn(sort_column), PlanTable.id)
            .offset(offset)
            .limit(limit)
        )
        count_query = select(func.count()).select_from(PlanTable)

        rows, total = await fetch_page_with_total(session=self.postgres_session, page_query=page_query, count_query=count_query)
        plans = [self._row_to_plan(row[0], policies=[self._row_to_policy(policy) for policy in row[0].policies]) for row in rows]

        return PlanPage(total=total, data=plans)

    async def get_plan_by_id(self, plan_id: int) -> Plan | PlanNotFoundError:
        statement = select(PlanTable).options(selectinload(PlanTable.policies)).where(PlanTable.id == plan_id)
        result = await self.postgres_session.execute(statement)
        plan_row = result.scalar_one_or_none()
        if plan_row is None:
            return PlanNotFoundError(id=plan_id)
        return self._row_to_plan(plan_row, policies=[self._row_to_policy(policy) for policy in plan_row.policies])

    async def get_plan_by_name(self, name: str) -> Plan | PlanNotFoundError:
        statement = select(PlanTable).options(selectinload(PlanTable.policies)).where(PlanTable.name == name)
        result = await self.postgres_session.execute(statement)
        plan_row = result.scalar_one_or_none()
        if plan_row is None:
            return PlanNotFoundError(name=name)
        return self._row_to_plan(plan_row, policies=[self._row_to_policy(policy) for policy in plan_row.policies])

    @with_lock(namespace="plan", key="name")
    async def create_plan(self, name: str, policies: list[PlanPolicy]) -> Plan | PlanAlreadyExistsError | RouterNotFoundError:
        missing_router = await self._find_missing_router(policies)
        if missing_router is not None:
            return missing_router

        try:
            result = await self.postgres_session.execute(
                insert(PlanTable)
                .values(name=name)
                .returning(
                    PlanTable.id,
                    PlanTable.name,
                    PlanTable.created,
                    PlanTable.updated,
                )
            )
            row = result.one()
        except IntegrityError as e:
            if "ix_plan_name" in str(e.orig):
                return PlanAlreadyExistsError(name=name)
            raise

        saved_policies = await self._insert_policies(plan_id=row.id, policies=policies)
        return self._row_to_plan(row, policies=saved_policies)

    @with_lock(namespace="plan", key="plan.id")
    async def update_plan(self, plan: Plan) -> Plan | PlanAlreadyExistsError | PlanNotFoundError | RouterNotFoundError:
        missing_router = await self._find_missing_router(plan.policies)
        if missing_router is not None:
            return missing_router

        statement = (
            update(table=PlanTable)
            .values(name=plan.name)
            .returning(
                PlanTable.id,
                PlanTable.name,
                PlanTable.created,
                PlanTable.updated,
            )
            .where(PlanTable.id == plan.id)
        )
        try:
            result = await self.postgres_session.execute(statement)
            row = result.one_or_none()
        except IntegrityError as e:
            if "ix_plan_name" in str(e.orig):
                return PlanAlreadyExistsError(name=plan.name)
            raise
        if row is None:
            return PlanNotFoundError(id=plan.id)

        await self.postgres_session.execute(delete(PlanPolicyTable).where(PlanPolicyTable.plan_id == plan.id))
        saved_policies = await self._insert_policies(plan_id=plan.id, policies=plan.policies)
        return self._row_to_plan(row, policies=saved_policies)

    @with_lock(namespace="plan", key="plan_id")
    async def delete_plan(self, plan_id: int) -> Plan | PlanHasUsersError | PlanNotFoundError:
        # retrieve the plan first to return its policies, the database cascade removes them with the plan
        result = await self.get_plan_by_id(plan_id=plan_id)
        match result:
            case PlanNotFoundError():
                return PlanNotFoundError(id=plan_id)
            case Plan() as plan:
                pass

        try:
            await self.postgres_session.execute(delete(PlanTable).where(PlanTable.id == plan_id))
        except IntegrityError as e:
            if "user_plan_id_fkey" in str(e.orig):
                return PlanHasUsersError(id=plan_id)
            raise

        return plan

    async def _find_missing_router(self, policies: list[PlanPolicy]) -> RouterNotFoundError | None:
        # Looked up rather than parsed from the foreign key error, whose detail is driver specific. A router deleted
        # between this check and the insert still surfaces as the foreign key error.
        if not policies:
            return None
        router_ids = [policy.router_id for policy in policies]
        result = await self.postgres_session.execute(select(RouterTable.id).where(RouterTable.id.in_(router_ids)))
        existing_router_ids = set(result.scalars())
        for router_id in router_ids:
            if router_id not in existing_router_ids:
                return RouterNotFoundError(id=router_id)
        return None

    async def _insert_policies(self, plan_id: int, policies: list[PlanPolicy]) -> list[PlanPolicy]:
        if not policies:
            return []

        result = await self.postgres_session.execute(
            postgres_insert(PlanPolicyTable)
            .values([{"plan_id": plan_id, **policy.model_dump()} for policy in policies])
            .on_conflict_do_nothing()
            .returning(
                PlanPolicyTable.router_id,
                PlanPolicyTable.tpm,
                PlanPolicyTable.tpd,
                PlanPolicyTable.rpm,
                PlanPolicyTable.rpd,
            )
        )
        return [self._row_to_policy(row) for row in result.all()]
