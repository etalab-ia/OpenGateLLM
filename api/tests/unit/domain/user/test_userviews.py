from datetime import UTC, datetime, timedelta

from api.domain.plan.entities import PlanPolicy
from api.tests.unit.use_case.factories import AuthenticatedUserFactory


class TestAuthenticatedUserViewHasExpired:
    def test_has_not_expired_when_expires_is_none(self):
        # Arrange
        user = AuthenticatedUserFactory(no_expiration=True)

        # Act & Assert
        assert user.has_expired is False

    def test_has_not_expired_when_expires_is_in_the_future(self):
        # Arrange
        user = AuthenticatedUserFactory(expires=datetime.now(tz=UTC) + timedelta(days=1))

        # Act & Assert
        assert user.has_expired is False

    def test_has_expired_when_expires_is_in_the_past(self):
        # Arrange
        user = AuthenticatedUserFactory(expires=datetime.now(tz=UTC) - timedelta(days=1))

        # Act & Assert
        assert user.has_expired is True

    def test_naive_expires_is_read_as_utc(self):
        # Arrange
        user = AuthenticatedUserFactory(expires=datetime.now(tz=UTC).replace(tzinfo=None) - timedelta(days=1))

        # Act & Assert
        assert user.expires.tzinfo == UTC
        assert user.has_expired is True


class TestAuthenticatedUserViewLimitsFor:
    def test_should_keep_only_the_limits_of_the_router(self):
        # Arrange
        router_limit = PlanPolicy(router_id=1, rpm=10)
        user = AuthenticatedUserFactory(policies=[router_limit, PlanPolicy(router_id=2, rpm=20)])

        # Act & Assert
        assert user.policy_for(router_id=1) == router_limit


class TestAuthenticatedUserViewCanAccessRouter:
    def test_should_grant_access_when_the_user_is_an_admin_without_limits_on_the_router(self):
        # Arrange
        user = AuthenticatedUserFactory(admin=True, policies=[])

        # Act & Assert
        assert user.can_access_router(router_id=1) is True

    def test_should_grant_access_when_the_user_has_non_zero_limits_on_the_router(self):
        # Arrange
        user = AuthenticatedUserFactory(policies=[PlanPolicy(router_id=1, rpm=10)], permissions=[])

        # Act & Assert
        assert user.can_access_router(router_id=1) is True

    def test_should_refuse_access_when_the_user_has_no_limit_on_the_router(self):
        # Arrange
        user = AuthenticatedUserFactory(policies=[PlanPolicy(router_id=2, rpm=10)], permissions=[])

        # Act & Assert
        assert user.can_access_router(router_id=1) is False

    def test_should_refuse_access_when_one_limit_on_the_router_is_zero(self):
        # Arrange
        user = AuthenticatedUserFactory(policies=[PlanPolicy(router_id=1, rpm=10, tpm=0)], permissions=[])

        # Act & Assert
        assert user.can_access_router(router_id=1) is False
