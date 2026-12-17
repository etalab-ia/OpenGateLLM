from pydantic import ValidationError
import pytest

from api.domain.user.entities import PlatformAccess, PlatformPermission, UserPriority
from api.tests.unit.use_case.factories import UserFactory

_MATCHING_IDENTITY = {
    "email": "user@test.com",
    "name": "Test User",
    "iss": "https://issuer.example.com",
    "sub": "oidc-subject",
    "claims": {"name": "Test User"},
    "organization_id": 1,
    "role_id": 10,
    "plan_id": 20,
}


class TestUserPriority:
    @pytest.mark.parametrize("priority", [1, 10])
    def test_should_be_valid_when_it_is_the_highest_or_the_lowest(self, priority):
        assert UserPriority(priority).value == priority

    @pytest.mark.parametrize("priority", [0, 11])
    def test_should_be_rejected_when_it_is_out_of_range(self, priority):
        with pytest.raises(ValidationError):
            UserPriority(priority)

    def test_should_be_five_when_it_is_the_default(self):
        assert UserPriority() == UserPriority(5)


class TestPlatformAccess:
    def test_should_drop_the_permissions_when_the_user_is_admin(self):
        # Act
        access = PlatformAccess(is_admin=True, permissions=frozenset({PlatformPermission.CAN_READ_USER}))

        # Assert
        assert access == PlatformAccess(is_admin=True, permissions=frozenset())

    def test_should_keep_the_permissions_when_the_user_is_not_admin(self):
        # Act
        access = PlatformAccess(is_admin=False, permissions=frozenset({PlatformPermission.CAN_READ_USER}))

        # Assert
        assert access.permissions == frozenset({PlatformPermission.CAN_READ_USER})


class TestUserNeedToUpdate:
    def test_should_return_false_when_all_fields_match(self):
        # Arrange
        user = UserFactory(
            email=_MATCHING_IDENTITY["email"],
            name=_MATCHING_IDENTITY["name"],
            iss=_MATCHING_IDENTITY["iss"],
            sub=_MATCHING_IDENTITY["sub"],
            claims=_MATCHING_IDENTITY["claims"],
            organization_id=_MATCHING_IDENTITY["organization_id"],
            role_id=_MATCHING_IDENTITY["role_id"],
            plan_id=_MATCHING_IDENTITY["plan_id"],
        )

        # Act / Assert
        assert user.need_to_update(**_MATCHING_IDENTITY) is False

    @pytest.mark.parametrize(
        "field,value",
        [
            ("email", "other@test.com"),
            ("name", "Other User"),
            ("iss", "https://other-issuer.example.com"),
            ("sub", "other-subject"),
            ("claims", {"other": True}),
            ("organization_id", 99),
            ("role_id", 99),
            ("plan_id", 99),
        ],
    )
    def test_should_return_true_when_a_field_differs(self, field, value):
        # Arrange
        user = UserFactory(
            email=_MATCHING_IDENTITY["email"],
            name=_MATCHING_IDENTITY["name"],
            iss=_MATCHING_IDENTITY["iss"],
            sub=_MATCHING_IDENTITY["sub"],
            claims=_MATCHING_IDENTITY["claims"],
            organization_id=_MATCHING_IDENTITY["organization_id"],
            role_id=_MATCHING_IDENTITY["role_id"],
            plan_id=_MATCHING_IDENTITY["plan_id"],
        )
        identity = {**_MATCHING_IDENTITY, field: value}

        # Act / Assert
        assert user.need_to_update(**identity) is True
