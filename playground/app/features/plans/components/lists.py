import reflex as rx

from app.core.variables import (
    ICON_SIZE_TINY,
    SIZE_MEDIUM,
    SPACING_SMALL,
    SPACING_TINY,
    TEXT_SIZE_LABEL,
    TEXT_SIZE_LARGE,
    TEXT_SIZE_MEDIUM,
)
from app.features.plans.components.dialogs import plan_create_dialog, plan_delete_dialog, plan_settings_dialog
from app.features.plans.models import Plan
from app.features.plans.state import POLICY_FIELDS, PlansState
from app.shared.components.buttons import action_buttons, add_button, delete_button, icon_button
from app.shared.components.lists import entity_list, entity_row


def plan_row_content(plan: Plan) -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.text(
                plan.name,
                size=TEXT_SIZE_LARGE,
                weight="bold",
                color=rx.color("mauve", 12),
            ),
            rx.tooltip(
                rx.badge(
                    plan.id.to_string(use_json=False),
                    variant="soft",
                    color_scheme="blue",
                ),
                content="ID",
            ),
            spacing=SPACING_SMALL,
        ),
        spacing=SPACING_SMALL,
        align_items="start",
        flex="1",
    )


def plan_row_description(plan: Plan) -> rx.Component:
    return rx.vstack(
        rx.hstack(
            rx.text(
                f"Created: {plan.created} • Updated: {plan.updated} • "
                + plan.policies.length().to(str)
                + " "
                + rx.cond(plan.policies.length() != 1, "policies", "policy"),
                size=TEXT_SIZE_LABEL,
                color=rx.color("mauve", 9),
            ),
            spacing=SPACING_SMALL,
        ),
        spacing=SPACING_SMALL,
        align_items="start",
        flex="1",
    )


def policy_router_select(plan: Plan, value: str, on_change, placeholder: str | None = None, disabled: bool | rx.Var[bool] = False) -> rx.Component:
    """Router select of a policy row: the routers that already have a row are not offered, but the one of the row."""
    return rx.select.root(
        rx.select.trigger(placeholder=placeholder, width="100%", variant="soft"),
        rx.select.content(
            rx.cond(value != "", rx.select.item(value, value=value)),
            rx.foreach(PlansState.free_routers[plan.id.to_string(use_json=False)], lambda name: rx.select.item(name, value=name)),
        ),
        value=value,
        on_change=on_change,
        disabled=disabled,
        size="1",
    )


def policy_value_cell(plan: Plan, policy: dict, index: int, field: str) -> rx.Component:
    """Editable value of a policy of the draft, empty means unlimited."""
    return rx.table.cell(
        rx.input(
            # the key remounts the input when its value changes elsewhere (row removed, router changed)
            key=plan.id.to_string(use_json=False)
            + "-"
            + index.to_string(use_json=False)
            + "-"
            + policy["router"].to_string(use_json=False)
            + "-"
            + field
            + "-"
            + policy[field].to_string(use_json=False),
            default_value=rx.cond(policy[field] != None, policy[field].to(str), ""),  # noqa: E711
            on_blur=lambda value: PlansState.set_policy_value(plan_id=plan.id.to_string(use_json=False), index=index, field=field, value=value),
            placeholder="Unlimited",
            type="number",
            min="0",
            size="1",
            variant="soft",
        ),
    )


def plan_policy_row(plan: Plan, policy: dict, index: int) -> rx.Component:
    """Editable row of the policies table."""
    return rx.table.row(
        rx.table.cell(
            policy_router_select(
                plan=plan,
                value=policy["router"],
                on_change=lambda router: PlansState.set_policy_router(plan_id=plan.id.to_string(use_json=False), index=index, router=router),
            ),
        ),
        *[policy_value_cell(plan=plan, policy=policy, index=index, field=field) for field in POLICY_FIELDS],
        rx.table.cell(
            action_buttons(
                icon_button(
                    "copy",
                    "Duplicate for another router",
                    on_click=PlansState.duplicate_policy_row(plan_id=plan.id.to_string(use_json=False), index=index),
                ),
                delete_button(on_click=lambda: PlansState.remove_policy_row(plan_id=plan.id.to_string(use_json=False), index=index)),
            ),
            justify="end",
        ),
        align="center",
    )


def plan_new_policy_row(plan: Plan) -> rx.Component:
    """Last row of the table: choosing a router adds a row."""
    return rx.table.row(
        rx.table.cell(
            policy_router_select(
                plan=plan,
                value="",
                on_change=lambda router: PlansState.add_policy(plan_id=plan.id.to_string(use_json=False), router=router),
                placeholder="Add a router...",
                disabled=PlansState.free_routers[plan.id.to_string(use_json=False)].length() == 0,
            ),
        ),
        rx.table.cell(col_span=5),
        align="center",
    )


def plan_policies_list(plan: Plan) -> rx.Component:
    """Compact policies table for a specific plan."""
    return rx.table.root(
        rx.table.header(
            rx.table.row(
                rx.table.column_header_cell("Router"),
                rx.table.column_header_cell(
                    rx.tooltip(
                        rx.hstack(
                            rx.text("RPM"),
                            rx.icon("info", size=ICON_SIZE_TINY),
                            spacing=SPACING_TINY,
                            align="center",
                        ),
                        content="Requests Per Minute",
                    ),
                ),
                rx.table.column_header_cell(
                    rx.tooltip(
                        rx.hstack(
                            rx.text("RPD"),
                            rx.icon("info", size=ICON_SIZE_TINY),
                            spacing=SPACING_TINY,
                            align="center",
                        ),
                        content="Requests Per Day",
                    ),
                ),
                rx.table.column_header_cell(
                    rx.tooltip(
                        rx.hstack(
                            rx.text("TPM"),
                            rx.icon("info", size=ICON_SIZE_TINY),
                            spacing=SPACING_TINY,
                            align="center",
                        ),
                        content="Tokens Per Minute",
                    ),
                ),
                rx.table.column_header_cell(
                    rx.tooltip(
                        rx.hstack(
                            rx.text("TPD"),
                            rx.icon("info", size=ICON_SIZE_TINY),
                            spacing=SPACING_TINY,
                            align="center",
                        ),
                        content="Tokens Per Day",
                    ),
                ),
                rx.table.column_header_cell(justify="end"),
            ),
        ),
        rx.table.body(
            rx.foreach(
                iterable=PlansState.policy_drafts[plan.id.to_string(use_json=False)],
                render_fn=lambda policy, index: plan_policy_row(plan=plan, policy=policy, index=index),
            ),
            plan_new_policy_row(plan=plan),
        ),
        variant="surface",
        width="100%",
    )


def plan_row(plan: Plan) -> rx.Component:
    """Display a single plan as an accordion item."""
    return rx.accordion.item(
        header=rx.box(
            entity_row(
                entity=plan,
                state=PlansState,
                row_content=plan_row_content(plan=plan),
                row_description=plan_row_description(plan=plan),
                with_settings=True,
                with_divider=False,
            ),
            width="100%",
        ),
        content=rx.vstack(
            rx.heading("Policies", size=TEXT_SIZE_MEDIUM),
            plan_policies_list(plan=plan),
            rx.hstack(
                rx.spacer(),
                rx.button(
                    rx.cond(PlansState.save_policies_loading, rx.spinner(size=SIZE_MEDIUM), "Save"),
                    on_click=PlansState.save_policies(plan=plan),
                    disabled=PlansState.save_policies_loading | ~PlansState.dirty_plans.contains(plan.id.to_string(use_json=False)),
                ),
                width="100%",
            ),
            spacing=SPACING_SMALL,
            align_items="start",
            width="100%",
        ),
        value=plan.id.to_string(use_json=False),
    )


def plans_list() -> rx.Component:
    """Plans list: each plan is an accordion item holding its policies table."""
    return rx.fragment(
        entity_list(
            state=PlansState,
            title="Plans",
            entities=PlansState.plans,
            renderer_entity_row=lambda plan, with_settings: plan_row(plan),
            no_entities_message="No plans yet",
            no_entities_description="Create your first plan to get started",
            delete_dialog=plan_delete_dialog(),
            settings_dialog=plan_settings_dialog(),
            sorting=True,
            pagination=True,
            actions=add_button("Create plan", on_click=lambda: PlansState.handle_create_entity_dialog_change(is_open=True)),
            opened=PlansState.opened_plans,
            on_opened_change=PlansState.set_opened_plans,
        ),
        plan_create_dialog(),
    )
