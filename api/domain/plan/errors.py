from dataclasses import dataclass


@dataclass
class PlanAlreadyExistsError:
    name: str


@dataclass
class PlanHasUsersError:
    id: int


@dataclass
class PlanNotFoundError:
    id: int | None = None
    name: str | None = None


@dataclass
class UserCannotReadPlanError:
    user_id: int


@dataclass
class UserCannotReadPlansError:
    user_id: int


@dataclass
class UserCannotCreatePlanError:
    user_id: int


@dataclass
class UserCannotUpdatePlanError:
    user_id: int


@dataclass
class UserCannotDeletePlanError:
    user_id: int
