from fastapi import APIRouter

from api.infrastructure.fastapi.routes import RouterName

router = APIRouter(prefix="/v1", tags=[RouterName.ADMIN.title()])

from . import keys, organizations, plans, projects, providers, roles, routerproviders, routers, users  # noqa: F401 E402
