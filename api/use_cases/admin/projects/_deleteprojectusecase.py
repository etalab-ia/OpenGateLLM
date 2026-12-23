from dataclasses import dataclass

from api.domain.project import ProjectAuthorization, ProjectRepository, ProjectUserRepository
from api.domain.project.entities import Project, ProjectUserRole
from api.domain.project.errors import ProjectIsDefaultError, ProjectNotFoundError, UserCannotDeleteProjectError


@dataclass
class DeleteProjectCommand:
    authenticated_user_id: int
    organization_id: int
    project_id: int


@dataclass
class DeleteProjectUseCaseSuccess:
    project: Project


type DeleteProjectUseCaseResult = DeleteProjectUseCaseSuccess | ProjectIsDefaultError | ProjectNotFoundError | UserCannotDeleteProjectError


class DeleteProjectUseCase:
    def __init__(
        self, project_repository: ProjectRepository, project_user_repository: ProjectUserRepository, project_authorization: ProjectAuthorization
    ):
        self.project_repository = project_repository
        self.project_user_repository = project_user_repository
        self.project_authorization = project_authorization

    async def execute(self, command: DeleteProjectCommand) -> DeleteProjectUseCaseResult:
        is_authorized = await self.project_authorization.can_delete_project(user_id=command.authenticated_user_id)

        if not is_authorized:
            return UserCannotDeleteProjectError(user_id=command.authenticated_user_id)

        result = await self.project_repository.get_project_by_id(project_id=command.project_id)

        match result:
            case Project() as project:
                pass
            case ProjectNotFoundError() as error:
                return error

        if project.organization_id != command.organization_id:
            return ProjectNotFoundError(id=command.project_id)

        if project.default:
            return ProjectIsDefaultError(id=project.id)

        deleted_project_users = await self.project_user_repository.delete_project_users(project_id=project.id)

        match await self.project_repository.delete_project(project_id=project.id):
            case Project() as deleted_project:
                pass
            case ProjectNotFoundError() as error:
                return error

        for project_user in deleted_project_users:
            match project_user.role:
                case ProjectUserRole.ADMIN:
                    await self.project_authorization.remove_project_admin(project_id=deleted_project.id, user_id=project_user.user_id)
                case ProjectUserRole.USER:
                    await self.project_authorization.remove_project_user(project_id=deleted_project.id, user_id=project_user.user_id)

        await self.project_authorization.unregister_project(project_id=deleted_project.id, organization_id=deleted_project.organization_id)

        return DeleteProjectUseCaseSuccess(project=deleted_project)
