from app.shared.models.entities import Entity
from app.shared.utils.timestamps import format_datetime


class Plan(Entity):
    """Plan model."""

    id: int | None = None
    name: str | None = None
    policies: list[dict] | None = None
    created: str | None = None
    updated: str | None = None


def parse_limit(value: str | None) -> int | None:
    """Parse a limit input, where an empty value means unlimited."""
    if value is None or value == "":
        return None
    return int(value)


def format_plan(plan: dict, router_names: dict[int, str]) -> Plan:
    """Format plan from OpenGateLLM format to Playground format."""
    policies = [
        {
            "router_id": policy["router_id"],
            "router": router_names.get(policy["router_id"], f"#{policy['router_id']}"),
            "tpm": policy["tpm"],
            "tpd": policy["tpd"],
            "rpm": policy["rpm"],
            "rpd": policy["rpd"],
        }
        for policy in plan["policies"]
    ]

    return Plan(
        id=plan["id"],
        name=plan["name"],
        policies=sorted(policies, key=lambda policy: policy["router"]),
        created=format_datetime(plan["created"]),
        updated=format_datetime(plan["updated"]),
    )


def policies_payload(policies: list[dict]) -> list[dict]:
    """Format policies from Playground format to OpenGateLLM format."""
    return [{key: policy[key] for key in ("router_id", "tpm", "tpd", "rpm", "rpd")} for policy in policies]


def upsert_policy(policies: list[dict], policy: dict) -> list[dict]:
    """Return the policies with the one of the same router replaced, or the new one appended."""
    others = [existing for existing in policies if existing["router_id"] != policy["router_id"]]
    return [*others, policy]


def remove_policy(policies: list[dict], router_id: int) -> list[dict]:
    """Return the policies without the one of the given router."""
    return [policy for policy in policies if policy["router_id"] != router_id]
