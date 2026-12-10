from datetime import UTC, datetime

from pydantic import ValidationError
import pytest

from api.domain.plan.entities import Plan, PlanPolicy


def _plan(**overrides) -> Plan:
    values = {"id": 1, "name": "plan", "policies": []} | overrides
    return Plan(**values)


def test_should_leave_every_limit_unlimited_when_policy_has_only_a_router():
    # Act
    policy = PlanPolicy(router_id=1)

    # Assert
    assert (policy.tpm, policy.tpd, policy.rpm, policy.rpd) == (None, None, None, None)


def test_should_reject_policy_when_a_limit_is_negative():
    # Act & Assert
    with pytest.raises(ValidationError):
        PlanPolicy(router_id=1, tpm=-1)


def test_should_keep_zero_limit_when_policy_blocks_a_router():
    # Act
    policy = PlanPolicy(router_id=1, rpm=0)

    # Assert
    assert policy.rpm == 0


def test_should_remove_duplicate_policies_when_same_router():
    # Arrange
    policies = [PlanPolicy(router_id=1, tpm=10), PlanPolicy(router_id=1, tpm=20), PlanPolicy(router_id=2, tpm=5)]

    # Act
    plan = _plan(policies=policies)

    # Assert
    assert plan.policies == [PlanPolicy(router_id=1, tpm=20), PlanPolicy(router_id=2, tpm=5)]


def test_should_replace_name_when_with_name_called():
    # Arrange
    plan = _plan(name="old", policies=[PlanPolicy(router_id=1, tpm=10)])

    # Act
    renamed = plan.with_name("new")

    # Assert
    assert renamed.name == "new"
    assert renamed.policies == plan.policies
    assert renamed.id == plan.id
    assert plan.name == "old"


def test_should_replace_policies_when_with_policies_called():
    # Arrange
    plan = _plan(policies=[PlanPolicy(router_id=1, tpm=10)])

    # Act
    updated = plan.with_policies([PlanPolicy(router_id=2, rpd=3)])
    cleared = plan.with_policies([])

    # Assert
    assert updated.policies == [PlanPolicy(router_id=2, rpd=3)]
    assert cleared.policies == []


def test_should_normalize_timestamps_to_utc_when_naive_datetimes_given():
    # Arrange
    created = datetime(2026, 1, 1)

    # Act
    plan = _plan(created=created)

    # Assert
    assert plan.created.tzinfo is UTC
