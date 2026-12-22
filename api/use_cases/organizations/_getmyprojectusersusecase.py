from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectUserRepository
from api.domain.project.entities import ProjectUserPage
from api.domain.project.errors import UserCannotReadProjectUsersError


@dataclass
class GetMyProjectUsersCommand:
    authenticated_user_id: int
    project_id: int
    offset: int
    limit: int


@dataclass
class GetMyProjectUsersUseCaseSuccess:
    project_user_page: ProjectUserPage


type GetMyProjectUsersUseCaseResult = GetMyProjectUsersUseCaseSuccess | UserCannotReadProjectUsersError


class GetMyProjectUsersUseCase:
    def __init__(self, project_user_repository: ProjectUserRepository, project_authorization: ProjectAuthorization):
        self.project_user_repository = project_user_repository
        self.project_authorization = project_authorization

    async def execute(self, command: GetMyProjectUsersCommand) -> GetMyProjectUsersUseCaseResult:
        is_authorized = await self.project_authorization.can_read_my_project(user_id=command.authenticated_user_id, project_id=command.project_id)

        if not is_authorized:
            return UserCannotReadProjectUsersError(user_id=command.authenticated_user_id)

        project_user_page = await self.project_user_repository.get_project_users_page(
            project_id=command.project_id, limit=command.limit, offset=command.offset
        )

        return GetMyProjectUsersUseCaseSuccess(project_user_page=project_user_page)
