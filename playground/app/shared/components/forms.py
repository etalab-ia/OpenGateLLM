from collections.abc import Callable
from typing import Any

import reflex as rx

from app.core.variables import HEADING_SIZE_FORM, ICON_SIZE_TINY, SIZE_MEDIUM, SPACING_MEDIUM, SPACING_TINY, TEXT_SIZE_LABEL


def _field_error(error: Any) -> rx.Component:
    """The error of a field, under it: shown only when there is one."""
    if error is None:
        return rx.fragment()
    return rx.cond(error, rx.text(error, size=TEXT_SIZE_LABEL, color=rx.color("red", 11)))


def _error_border(error: Any) -> dict[str, Any]:
    """A red border on a field in error. Radix draws the border of inputs and selects as an inset box-shadow."""
    if error is None:
        return {}
    return {"box_shadow": rx.cond(error, f"inset 0 0 0 1px {rx.color('red', 8)}", "")}


def entity_form_select_field(
    label: str,
    items: rx.var,
    value: Any = None,
    on_change: Callable | None = None,
    disabled: bool = False,
    tooltip: str | None = None,
    error: Any = None,
    bold_item: str | None = None,
    **kwargs,
) -> rx.Component:
    """Select field; `bold_item`, when set, is shown in bold at the top of the dropdown (`items` holds the other ones)."""
    normalized_value: Any = ""
    if value is None:
        normalized_value = ""
    elif hasattr(value, "to"):
        normalized_value = rx.cond(value != None, value.to(str), "")  # noqa: E711
    else:
        normalized_value = value

    return rx.vstack(
        rx.cond(
            bool(tooltip),
            rx.hstack(
                rx.text(label, size=TEXT_SIZE_LABEL, weight="bold"),
                rx.tooltip(
                    rx.icon("info", size=ICON_SIZE_TINY, color=rx.color("mauve", 10)),
                    content=tooltip,
                ),
                spacing=SPACING_TINY,
                align="center",
            ),
            rx.text(label, size=TEXT_SIZE_LABEL, weight="bold"),
        ),
        rx.select(
            items=items,
            value=normalized_value,
            on_change=on_change,
            disabled=disabled,
            **_error_border(error),
            **kwargs,
            width="100%",
        )
        if bold_item is None
        else rx.select.root(
            rx.select.trigger(placeholder=kwargs.get("placeholder"), width="100%", **_error_border(error)),
            rx.select.content(
                rx.select.item(rx.text(bold_item, weight="bold"), value=bold_item),
                rx.select.separator(),
                rx.foreach(items, lambda item: rx.select.item(item, value=item)),
            ),
            value=normalized_value,
            on_change=on_change,
            disabled=disabled,
            width="100%",
        ),
        _field_error(error),
        spacing=SPACING_TINY,
        width="100%",
    )


def entity_form_input_field(
    label: str,
    value: Any,
    on_change: Callable | None = None,
    tooltip: str | None = None,
    error: Any = None,
    **kwargs: Any,
) -> rx.Component:
    normalized_value: Any = ""
    if value is None:
        normalized_value = ""
    elif hasattr(value, "to"):
        normalized_value = rx.cond(value != None, value.to(str), "")  # noqa: E711
    else:
        normalized_value = value

    return rx.vstack(
        rx.cond(
            bool(tooltip),
            rx.hstack(
                rx.text(label, size=TEXT_SIZE_LABEL, weight="bold"),
                rx.tooltip(
                    rx.icon("info", size=ICON_SIZE_TINY, color=rx.color("mauve", 10)),
                    content=tooltip,
                ),
                spacing=SPACING_TINY,
                align="center",
            ),
            rx.text(label, size=TEXT_SIZE_LABEL, weight="bold"),
        ),
        rx.input(
            value=normalized_value,
            on_change=on_change,
            width="100%",
            **_error_border(error),
            **kwargs,
        ),
        _field_error(error),
        spacing=SPACING_TINY,
        width="100%",
    )


def entity_form_checkbox_field(
    label: str,
    value: Any,
    description: str | None = None,
    on_change: Callable | None = None,
    tooltip: str | None = None,
    **kwargs: Any,
) -> rx.Component:
    normalized_checked: Any = False
    if value is None:
        normalized_checked = False
    elif hasattr(value, "to"):
        normalized_checked = rx.cond(value != None, value.to(bool), False)  # noqa: E711
    else:
        normalized_checked = value

    return rx.hstack(
        rx.checkbox(
            checked=normalized_checked,
            on_change=on_change,
            **kwargs,
        ),
        rx.vstack(
            rx.cond(
                bool(tooltip),
                rx.hstack(
                    rx.text(label, size=TEXT_SIZE_LABEL, weight="bold"),
                    rx.tooltip(
                        rx.icon("info", size=ICON_SIZE_TINY, color=rx.color("mauve", 10)),
                        content=tooltip,
                    ),
                    spacing=SPACING_TINY,
                    align="center",
                ),
                rx.text(label, size=TEXT_SIZE_LABEL, weight="bold"),
            ),
            rx.cond(
                bool(description),
                rx.text(description, size=TEXT_SIZE_LABEL),
            ),
            align="start",
            spacing="0",
        ),
        spacing=SPACING_MEDIUM,
        width="100%",
    )


def entity_form_permissions_field(
    groups: dict[str, dict[str, str]],
    values: Any,
    is_admin: Any,
    on_item_change: Callable,
    on_admin_change: Callable,
    admin_only_permissions: frozenset[str] = frozenset(),
    tooltip: str | None = None,
    admin_tooltip: str | None = None,
    disabled: Any = False,
) -> rx.Component:
    """An admin checkbox above one checkbox per permission, grouped under a title: `groups` maps each title to its permissions by label.

    `on_item_change` receives the permission and whether it is now granted.
    An admin holds every permission, so their boxes are shown checked and locked; `values` is left untouched.
    The boxes of `admin_only_permissions` are always locked: they cannot be granted one by one.
    """
    return rx.vstack(
        rx.hstack(
            rx.heading("Platform permissions", size=HEADING_SIZE_FORM),
            rx.cond(
                bool(tooltip),
                rx.tooltip(rx.icon("info", size=ICON_SIZE_TINY, color=rx.color("mauve", 10)), content=tooltip),
            ),
            spacing=SPACING_TINY,
            align="center",
        ),
        rx.divider(),
        # a card without its background and border, so that the box lines up with those of the cards below
        rx.card(
            entity_form_checkbox_field(label="Admin", value=is_admin, on_change=on_admin_change, tooltip=admin_tooltip, disabled=disabled),
            style={"&::before, &::after": {"display": "none"}},
        ),
        rx.grid(
            *[
                rx.card(
                    rx.vstack(
                        rx.text(title, size=TEXT_SIZE_LABEL, weight="bold"),
                        *[
                            rx.checkbox(
                                label,
                                checked=is_admin | values.contains(permission),
                                on_change=lambda checked, permission=permission: on_item_change(permission, checked),
                                disabled=True if permission in admin_only_permissions else is_admin | disabled,
                            )
                            for label, permission in permissions.items()
                        ],
                        spacing=SPACING_TINY,
                    )
                )
                for title, permissions in groups.items()
            ],
            columns="3",
            spacing=SPACING_MEDIUM,
            width="100%",
        ),
        spacing=SPACING_MEDIUM,
        width="100%",
        grid_column="1 / -1",
    )


def entity_settings_form(state: rx.State, title: str, fields: rx.grid) -> rx.Component:
    """Form to display information about an entity and edit it."""
    return rx.card(
        rx.vstack(
            rx.heading(title, size=HEADING_SIZE_FORM),
            rx.divider(),
            fields,
            rx.hstack(
                rx.spacer(),
                rx.button(
                    rx.cond(
                        state.edit_entity_loading,
                        rx.spinner(size=SIZE_MEDIUM),
                        "Update",
                    ),
                    on_click=state.edit_entity,
                    disabled=state.edit_entity_loading,
                ),
                width="100%",
            ),
            spacing=SPACING_MEDIUM,
            width="100%",
        ),
        width="100%",
    )


def entity_create_form(state: rx.State, title: str, fields: rx.grid) -> rx.Component:
    """Form to create a new entity."""
    return rx.card(
        rx.vstack(
            rx.heading(title, size=HEADING_SIZE_FORM),
            rx.divider(),
            fields,
            rx.hstack(
                rx.spacer(),
                rx.button(
                    rx.cond(
                        state.create_entity_loading,
                        rx.spinner(size=SIZE_MEDIUM),
                        "Create",
                    ),
                    on_click=state.create_entity,
                    disabled=state.create_entity_loading,
                ),
                width="100%",
            ),
            spacing=SPACING_MEDIUM,
            width="100%",
        ),
        width="100%",
    )
