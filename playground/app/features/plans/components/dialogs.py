import reflex as rx

from app.features.plans.components.forms import plan_settings_form_fields
from app.features.plans.state import PlansState
from app.shared.components.dialogs import entity_delete_dialog, entity_settings_dialog


def plan_settings_dialog() -> rx.Component:
    return entity_settings_dialog(
        state=PlansState,
        title="Settings",
        fields=plan_settings_form_fields(),
    )


def plan_delete_dialog() -> rx.Component:
    return entity_delete_dialog(
        state=PlansState,
        title="Delete plan",
        description="Are you sure you want to delete this plan? This action cannot be undone.",
    )
