import reflex as rx

from app.core.variables import PADDING_PAGE, SPACING_XL
from app.features.plans.components.headers import plans_header
from app.features.plans.components.lists import plans_list


def plans_page() -> rx.Component:
    """Plans management page."""
    return rx.box(
        rx.scroll_area(
            rx.vstack(
                plans_header(),
                # the list is stretched no further than readable; the header spans the whole page
                rx.box(plans_list(), width="100%", max_width="1200px", margin_x="auto"),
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
