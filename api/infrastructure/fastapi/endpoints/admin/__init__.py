from fastapi import APIRouter

from api.infrastructure.fastapi.routes import RouterName

router = APIRouter(prefix="/v1", tags=[RouterName.ADMIN.title()])

from . import keys, organizationprojects, organizations, plans, providers, roles, routerproviders, routers, users  # noqa: F401 E402
