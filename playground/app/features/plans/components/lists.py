import reflex as rx

from app.core.variables import (
    HEADING_SIZE_SECTION,
    ICON_SIZE_EMPTY_STATE,
    ICON_SIZE_MEDIUM,
    ICON_SIZE_TINY,
    PADDING_MEDIUM,
    PADDING_PAGE,
    SIZE_MEDIUM,
    SPACING_LARGE,
    SPACING_NONE,
    SPACING_SMALL,
    SPACING_TINY,
    TEXT_SIZE_LABEL,
    TEXT_SIZE_LARGE,
    TEXT_SIZE_MEDIUM,
)
from app.features.plans.components.dialogs import plan_create_dialog, plan_delete_dialog, plan_settings_dialog
from app.features.plans.components.forms import plan_create_limit_form
from app.features.plans.models import Plan
from app.features.plans.state import PlansState
from app.shared.components.lists import entity_pagination, entity_row, entity_sorting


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
                    plan.id.to(str),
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
                + " limit"
                + rx.cond(plan.policies.length() != 1, "s", ""),
                size=TEXT_SIZE_LABEL,
                color=rx.color("mauve", 9),
            ),
            spacing=SPACING_SMALL,
        ),
        spacing=SPACING_SMALL,
        align_items="start",
        flex="1",
    )


def plan_policy_row(plan: Plan, policy: dict) -> rx.Component:
    """Display a row with all limits for a router."""
    return rx.table.row(
        rx.table.cell(
            rx.text(
                policy["router"],
                size=TEXT_SIZE_LABEL,
                weight="medium",
                color=rx.color("mauve", 12),
            ),
        ),
        rx.table.cell(
            rx.cond(
                policy["rpm"] != None,  # noqa: E711
                rx.text(policy["rpm"].to(str), weight="medium", size=TEXT_SIZE_LABEL),
                rx.text("Unlimited", size=TEXT_SIZE_LABEL, color=rx.color("mauve", 11)),
            ),
        ),
        rx.table.cell(
            rx.cond(
                policy["rpd"] != None,  # noqa: E711
                rx.text(policy["rpd"].to(str), weight="medium", size=TEXT_SIZE_LABEL),
                rx.text("Unlimited", size=TEXT_SIZE_LABEL, color=rx.color("mauve", 11)),
            ),
        ),
        rx.table.cell(
            rx.cond(
                policy["tpm"] != None,  # noqa: E711
                rx.text(policy["tpm"].to(str), weight="medium", size=TEXT_SIZE_LABEL),
                rx.text("Unlimited", size=TEXT_SIZE_LABEL, color=rx.color("mauve", 11)),
            ),
        ),
        rx.table.cell(
            rx.cond(
                policy["tpd"] != None,  # noqa: E711
                rx.text(policy["tpd"].to(str), weight="medium", size=TEXT_SIZE_LABEL),
                rx.text("Unlimited", size=TEXT_SIZE_LABEL, color=rx.color("mauve", 11)),
            ),
        ),
        rx.table.cell(
            rx.button(
                rx.icon("trash-2", size=ICON_SIZE_MEDIUM),
                on_click=lambda: PlansState.delete_limit(plan=plan, router_id=policy["router_id"]),
                variant="soft",
                color_scheme="red",
                size=TEXT_SIZE_LABEL,
            ),
            justify="end",
        ),
        align="center",
    )


def plan_limits_list(plan: Plan) -> rx.Component:
    """Compact limits table for a specific plan."""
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
                iterable=plan.policies,
                render_fn=lambda policy: plan_policy_row(plan=plan, policy=policy),
            ),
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
            ),
            width="100%",
        ),
        content=rx.vstack(
            rx.heading("Limits", size=TEXT_SIZE_MEDIUM),
            rx.cond(
                plan.policies.length() > 0,
                plan_limits_list(plan=plan),
                rx.center(
                    rx.text(
                        "No limits configured.",
                        size=TEXT_SIZE_LABEL,
                        color=rx.color("mauve", 9),
                    ),
                    width="100%",
                    padding="1em",
                ),
            ),
            plan_create_limit_form(plan=plan),
            spacing=SPACING_SMALL,
            align_items="start",
            width="100%",
        ),
        value=plan.id.to(str),
    )


def plans_list() -> rx.Component:
    """Plans list."""

    state = PlansState
    title = "Plans"
    entities = PlansState.plans
    settings_dialog = plan_settings_dialog()
    delete_dialog = plan_delete_dialog()
    no_entities_message = "No plans yet"
    no_entities_description = "Create your first plan to get started"
    filters = None
    sorting = True
    pagination = True

    return rx.vstack(
        rx.card(
            rx.vstack(
                rx.hstack(
                    rx.heading(title, size=HEADING_SIZE_SECTION),
                    rx.badge(
                        entities.length(),
                        variant="soft",
                        color_scheme="purple",
                    ),
                    rx.spacer(),
                    filters if filters else rx.fragment(),
                    entity_sorting(state) if sorting else rx.fragment(),
                    rx.button(
                        rx.icon("plus", size=ICON_SIZE_MEDIUM),
                        "Create plan",
                        on_click=lambda: state.handle_create_entity_dialog_change(is_open=True),
                        variant="soft",
                    ),
                    align="center",
                    spacing=SPACING_SMALL,
                    width="100%",
                    padding=PADDING_MEDIUM,
                ),
                rx.divider(),
                rx.cond(
                    state.entities_loading,
                    rx.center(
                        rx.spinner(size=SIZE_MEDIUM),
                        width="100%",
                        padding=PADDING_PAGE,
                    ),
                    rx.cond(
                        entities.length() > 0,
                        # Custom change from entity_list to accordion
                        rx.accordion.root(
                            rx.foreach(iterable=entities, render_fn=plan_row),
                            type="multiple",
                            value=state.opened_plans,
                            on_value_change=state.set_opened_plans,
                            width="100%",
                            variant="ghost",
                            style={
                                "& button[aria-expanded] > svg": {
                                    "display": "none",
                                },
                            },
                        ),
                        rx.center(
                            rx.vstack(
                                rx.icon("traffic-cone", size=ICON_SIZE_EMPTY_STATE, color=rx.color("mauve", 8)),
                                rx.text(
                                    no_entities_message,
                                    size=TEXT_SIZE_LARGE,
                                    color=rx.color("mauve", 10),
                                ),
                                rx.text(
                                    no_entities_description,
                                    size=TEXT_SIZE_LABEL,
                                    color=rx.color("mauve", 9),
                                ),
                                spacing=SPACING_SMALL,
                            ),
                            width="100%",
                            padding=PADDING_PAGE,
                        ),
                    ),
                ),
                rx.hstack(
                    entity_pagination(state),
                    width="100%",
                    justify="end",
                    padding=PADDING_MEDIUM,
                )
                if pagination
                else rx.spacer(),
                spacing=SPACING_NONE,
                width="100%",
            ),
            width="100%",
            padding=SPACING_NONE,
        ),
        plan_create_dialog(),
        settings_dialog if settings_dialog else rx.fragment(),
        delete_dialog,
        spacing=SPACING_LARGE,
        width="100%",
    )
