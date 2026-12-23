from dataclasses import dataclass


@dataclass
class ProjectNotFoundError:
    id: int


@dataclass
class ProjectIsDefaultError:
    id: int


@dataclass
class UserNotRemovableFromDefaultProjectError:
    user_id: int
    project_id: int


@dataclass
class UserNotInProjectOrganizationError:
    user_id: int
    project_id: int


@dataclass
class UserCannotReadProjectError:
    user_id: int


@dataclass
class UserCannotReadProjectsError:
    user_id: int


@dataclass
class UserCannotUpdateProjectError:
    user_id: int


@dataclass
class UserCannotCreateProjectUserError:
    user_id: int


@dataclass
class UserCannotDeleteProjectError:
    user_id: int


@dataclass
class UserCannotUpdateProjectUserError:
    user_id: int


@dataclass
class UserCannotDeleteProjectUserError:
    user_id: int


@dataclass
class ProjectUserNotFoundError:
    project_id: int
    user_id: int


@dataclass
class ProjectUserAlreadyExistsError:
    project_id: int
    user_id: int


@dataclass
class UserCannotReadProjectUsersError:
    user_id: int
