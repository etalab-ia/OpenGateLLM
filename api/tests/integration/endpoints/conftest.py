import pytest_asyncio


@pytest_asyncio.fixture(scope="function", autouse=True)
async def _restore_dependency_overrides(app):
    snapshot = dict(app.dependency_overrides)
    yield
    app.dependency_overrides.clear()
    app.dependency_overrides.update(snapshot)


@pytest_asyncio.fixture(autouse=True)
async def _openfga_store(openfga_client):
    """Every authenticated request checks the platform admin in OpenFGA, so each test needs its store."""
