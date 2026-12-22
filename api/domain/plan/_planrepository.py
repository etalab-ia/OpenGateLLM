from abc import ABC, abstractmethod

from api.domain import SortField, SortOrder
from api.domain.plan.entities import Plan, PlanPage, PlanPolicy
from api.domain.plan.errors import PlanAlreadyExistsError, PlanHasUsersError, PlanNotFoundError
from api.domain.router.errors import RouterNotFoundError


class PlanRepository(ABC):
    @abstractmethod
    async def create_plan(self, name: str, policies: list[PlanPolicy]) -> Plan | PlanAlreadyExistsError | RouterNotFoundError:
        pass

    @abstractmethod
    async def get_plan_by_id(self, plan_id: int) -> Plan | PlanNotFoundError:
        pass

    @abstractmethod
    async def get_plan_by_name(self, name: str) -> Plan | PlanNotFoundError:
        pass

    @abstractmethod
    async def update_plan(self, plan: Plan) -> Plan | PlanAlreadyExistsError | PlanNotFoundError | RouterNotFoundError:
        pass

    @abstractmethod
    async def delete_plan(self, plan_id: int) -> Plan | PlanHasUsersError | PlanNotFoundError:
        pass

    @abstractmethod
    async def get_plans_page(
        self,
        limit: int,
        offset: int,
        sort_by: SortField,
        sort_order: SortOrder,
    ) -> PlanPage:
        pass
