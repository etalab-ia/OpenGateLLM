from dataclasses import dataclass


@dataclass
class PlanAlreadyExistsError:
    name: str


@dataclass
class PlanNotFoundError:
    id: int


@dataclass
class UserCannotReadPlanError:
    user_id: int
