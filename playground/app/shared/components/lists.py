from collections.abc import Callable

from pydantic import BaseModel
import reflex as rx

from app.core.variables import (
    HEADING_SIZE_SECTION,
    ICON_SIZE_EMPTY_STATE,
    PADDING_PAGE,
    SIZE_MEDIUM,
    SPACING_LARGE,
    SPACING_MEDIUM,
    SPACING_NONE,
    SPACING_SMALL,
    TEXT_SIZE_LABEL,
    TEXT_SIZE_LARGE,
)
from app.shared.components.buttons import action_buttons, delete_button, settings_button


def entity_row(
    entity: BaseModel,
    state: rx.State,
    row_content: rx.Component,
    row_description: rx.Component,
    with_settings: bool = False,
    show_delete: bool | rx.Var[bool] = True,
    delete_label: str = "Delete",
    actions: rx.Component | None = None,
    with_divider: bool = True,
) -> rx.Component:
    """Display a single entity item with update and delete buttons."""
    return rx.box(
        rx.hstack(
            rx.vstack(
                row_content,
                row_description,
                spacing=SPACING_SMALL,
                align_items="start",
                flex="1",
            ),
            action_buttons(
                actions if actions else rx.fragment(),
                rx.cond(
                    with_settings,
                    settings_button(
                        on_click=lambda: state.set_entity_settings(entity=entity).stop_propagation,
                    ),
                ),
                # hidden, not removed: the other buttons of the row stay aligned with those of the rows that have it
                delete_button(
                    on_click=lambda: state.set_entity_to_delete(entity=entity).stop_propagation,
                    label=delete_label,
                    disabled=state.delete_entity_loading,
                    loading=state.delete_entity_loading,
                    visibility=rx.cond(show_delete, "visible", "hidden"),
                ),
            ),
            width="100%",
            align="center",
            justify="between",
            padding_y="0.75em",
        ),
        rx.divider() if with_divider else rx.fragment(),
        width="100%",
    )


def entity_pagination(state: rx.State) -> rx.Component:
    """Pagination controls for entity list."""
    return rx.hstack(
        rx.button(
            "Prev",
            on_click=state.prev_page,
            disabled=state.page <= 1,
        ),
        rx.text(
            f"Page {state.page} / {state.total_pages}",
        ),
        rx.button(
            "Next",
            on_click=state.next_page,
            disabled=state.page >= state.total_pages,
        ),
        spacing=SPACING_MEDIUM,
        align="center",
    )


def entity_sorting(state: rx.State) -> rx.Component:
    """Sorting controls for entities."""
    return rx.hstack(
        rx.text("Sort", size=TEXT_SIZE_LABEL, color=rx.color("mauve", 11)),
        rx.select(
            items=state.order_by_options,
            value=state.order_by_value,
            on_change=state.set_order_by,
            width="80px",
        ),
        rx.select(
            items=state.order_direction_options,
            value=state.order_direction_value,
            on_change=state.set_order_direction,
            width="80px",
        ),
        spacing=SPACING_SMALL,
        align="center",
    )


def entity_list(
    state: rx.State,
    title: str,
    entities: rx.var,
    renderer_entity_row: Callable,
    no_entities_message: str | rx.Var[str],
    no_entities_description: str | rx.Var[str],
    delete_dialog: rx.Component,
    settings_dialog: rx.Component | None = None,
    filters: rx.Component | None = None,
    sorting: bool = False,
    pagination: bool = False,
    actions: rx.Component | None = None,
    new_rows: rx.Component | None = None,
    opened: rx.Var[list[str]] | None = None,
    on_opened_change: rx.EventHandler | None = None,
) -> rx.Component:
    """Display list of entities with sorting and pagination; with `opened`, the rows are the items of an accordion."""
    rows = rx.foreach(iterable=entities, render_fn=lambda entity: renderer_entity_row(entity, bool(settings_dialog)))
    return rx.vstack(
        rx.card(
            rx.vstack(
                rx.hstack(
                    rx.heading(title, size=HEADING_SIZE_SECTION),
                    rx.spacer(),
                    filters if filters else rx.fragment(),
                    entity_sorting(state) if sorting else rx.fragment(),
                    actions if actions else rx.fragment(),
                    align="center",
                    spacing=SPACING_SMALL,
                    width="100%",
                ),
                rx.divider(),
                new_rows if new_rows else rx.fragment(),
                rx.cond(
                    state.entities_loading,
                    rx.center(
                        rx.spinner(size=SIZE_MEDIUM),
                        width="100%",
                        padding=PADDING_PAGE,
                    ),
                    rx.cond(
                        entities.length() > 0,
                        rx.vstack(rows, spacing=SPACING_NONE, width="100%")
                        if opened is None
                        else entity_accordion(rows, value=opened, on_value_change=on_opened_change),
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
                )
                if pagination
                else rx.spacer(),
                spacing=SPACING_MEDIUM,
                width="100%",
            ),
            width="100%",
        ),
        settings_dialog if settings_dialog else rx.fragment(),
        delete_dialog,
        spacing=SPACING_LARGE,
        width="100%",
    )


def entity_accordion(*items: rx.Component, value: rx.Var[list[str]], on_value_change: rx.EventHandler) -> rx.Component:
    """Accordion of entities: no chevron, a rule above each item but the first, several items open at once."""
    return rx.accordion.root(
        *items,
        type="multiple",
        value=value,
        on_value_change=on_value_change,
        width="100%",
        variant="ghost",
        style={
            # the chevron of the trigger, not the icons of the buttons in it
            "& button[aria-expanded] > svg": {"display": "none"},
            # the first item is topped by the rule of the header of the list
            "& > *:not(:first-child)": {"border_top": f"1px solid {rx.color('mauve', 6)}"},
        },
    )
