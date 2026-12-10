from dataclasses import dataclass


@dataclass
class PlanAlreadyExistsError:
    name: str


@dataclass
class PlanNotFoundError:
    id: int
