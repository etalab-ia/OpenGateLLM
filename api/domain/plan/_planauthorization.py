from abc import ABC, abstractmethod


class PlanAuthorization(ABC):
    @abstractmethod
    async def can_create_plan(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_read_plans(self, user_id: int) -> bool:
        pass

    @abstractmethod
    async def can_read_plan(self, user_id: int, plan_id: int) -> bool:
        pass

    @abstractmethod
    async def can_update_plan(self, user_id: int, plan_id: int) -> bool:
        pass

    @abstractmethod
    async def can_delete_plan(self, user_id: int, plan_id: int) -> bool:
        pass
