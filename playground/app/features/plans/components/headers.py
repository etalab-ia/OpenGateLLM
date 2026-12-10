import reflex as rx

from app.features.plans.state import PlansState
from app.shared.components.headers import entity_header


def plans_header() -> rx.Component:
    """Plans header."""
    return entity_header(title="Plans management", state=PlansState)
