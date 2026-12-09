from collections.abc import Awaitable, Callable

from openfga_sdk.client.models import ClientTuple
import pytest_asyncio


@pytest_asyncio.fixture(scope="function", autouse=True)
async def _restore_dependency_overrides(app):
    snapshot = dict(app.dependency_overrides)
    yield
    app.dependency_overrides.clear()
    app.dependency_overrides.update(snapshot)


@pytest_asyncio.fixture
async def grant_platform_admin(openfga_client) -> Callable[[int], Awaitable[None]]:
    async def grant(user_id: int) -> None:
        await openfga_client.write_tuples([ClientTuple(user=f"user:{user_id}", relation="admin", object="platform:api")])

    return grant
