from pydantic import ValidationError
import pytest

from api.infrastructure.fastapi.schemas.admin.plans import CreatePlanBody, UpdatePlanBody


class TestUpdatePlanBody:
    def test_should_require_policies(self):
        # Act / Assert
        with pytest.raises(ValidationError):
            UpdatePlanBody(name="gold")

    def test_should_accept_an_empty_policies_list_to_clear_them(self):
        # Act
        body = UpdatePlanBody(name="gold", policies=[])

        # Assert
        assert body.policies == []

    def test_should_reject_two_policies_on_the_same_router(self):
        # Act / Assert
        with pytest.raises(ValidationError, match=r"same router: \[1\]"):
            UpdatePlanBody(name="gold", policies=[{"router_id": 1, "tpm": 10}, {"router_id": 1, "tpm": 20}])


class TestCreatePlanBody:
    def test_should_accept_policies_on_distinct_routers(self):
        # Act
        body = CreatePlanBody(name="gold", policies=[{"router_id": 1, "tpm": 10}, {"router_id": 2, "rpd": 5}])

        # Assert
        assert [policy.router_id for policy in body.policies] == [1, 2]

    def test_should_default_to_no_policies_when_policies_are_omitted(self):
        # Act
        body = CreatePlanBody(name="gold")

        # Assert
        assert body.policies == []

    def test_should_reject_two_policies_on_the_same_router(self):
        # Act / Assert
        with pytest.raises(ValidationError, match=r"same router: \[1\]"):
            CreatePlanBody(name="gold", policies=[{"router_id": 1, "tpm": 10}, {"router_id": 1, "tpm": 20}])

    def test_should_list_every_duplicated_router_once_when_several_are_repeated(self):
        # Act / Assert
        with pytest.raises(ValidationError, match=r"same router: \[1, 2\]"):
            CreatePlanBody(
                name="gold",
                policies=[{"router_id": 2}, {"router_id": 1}, {"router_id": 2}, {"router_id": 1}, {"router_id": 1}],
            )

    @pytest.mark.parametrize(
        "payload",
        [
            {"name": "gold", "unknown": "x"},
            {"name": "gold", "policies": [{"router_id": 1, "type": "tpm", "value": 10}]},
            {"name": "gold", "policies": [{"router_id": 1, "tpm": -1}]},
            {"name": "   "},
        ],
    )
    def test_should_reject_unknown_fields_negative_limits_and_blank_names(self, payload):
        # Act / Assert
        with pytest.raises(ValidationError):
            CreatePlanBody(**payload)
