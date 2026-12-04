from unittest.mock import create_autospec

import pytest

from api.dependencies import _get_provider_authorization
from api.domain.provider import ProviderAuthorization


@pytest.fixture
def mock_provider_authorization(app):
    # No OpenFGA server in the tests: the port answers in its place.
    mock_authorization = create_autospec(ProviderAuthorization, instance=True, spec_set=True)
    mock_authorization.can_read_provider.return_value = True
    mock_authorization.can_update_provider.return_value = True
    app.dependency_overrides[_get_provider_authorization] = lambda: mock_authorization
    return mock_authorization
