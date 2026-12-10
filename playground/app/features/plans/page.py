import reflex as rx

from app.core.variables import PADDING_PAGE, SPACING_XL
from app.features.plans.components.forms import plan_create_form
from app.features.plans.components.headers import plans_header
from app.features.plans.components.lists import plans_list


def plans_page() -> rx.Component:
    """Plans management page."""
    return rx.box(
        rx.scroll_area(
            rx.vstack(
                plans_header(),
                plan_create_form(),
                plans_list(),
                spacing=SPACING_XL,
                width="100%",
                padding=PADDING_PAGE,
            ),
            height="100%",
        ),
        flex="1",
        width="100%",
        height="auto",
        background_color=rx.color("mauve", 1),
    )
