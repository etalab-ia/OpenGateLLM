import pytest

from api.infrastructure.openfga import OpenFgaPlanAuthorization

NON_ADMIN_ID = 2
PLAN_ID = 1
CHECKS = [
    pytest.param(lambda authorization, user_id: authorization.can_create_plan(user_id=user_id), id="can_create_plan"),
    pytest.param(lambda authorization, user_id: authorization.can_read_plans(user_id=user_id), id="can_read_plans"),
    pytest.param(lambda authorization, user_id: authorization.can_read_plan(user_id=user_id, plan_id=PLAN_ID), id="can_read_plan"),
    pytest.param(lambda authorization, user_id: authorization.can_update_plan(user_id=user_id, plan_id=PLAN_ID), id="can_update_plan"),
    pytest.param(lambda authorization, user_id: authorization.can_delete_plan(user_id=user_id, plan_id=PLAN_ID), id="can_delete_plan"),
]


@pytest.fixture
def plan_authorization(authorization_client) -> OpenFgaPlanAuthorization:
    return OpenFgaPlanAuthorization(openfga_client=authorization_client)


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
async def test_should_allow_when_the_user_is_platform_admin(plan_authorization, platform_admin_id, check):
    # Act
    allowed = await check(plan_authorization, platform_admin_id)

    # Assert
    assert allowed is True


@pytest.mark.asyncio(loop_scope="session")
@pytest.mark.parametrize("check", CHECKS)
@pytest.mark.usefixtures("platform_admin_id")
async def test_should_deny_when_the_user_is_not_platform_admin(plan_authorization, check):
    # Act
    allowed = await check(plan_authorization, NON_ADMIN_ID)

    # Assert
    assert allowed is False
