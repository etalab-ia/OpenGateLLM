import reflex as rx

from app.features.plans.components.headers import plans_header
from app.features.plans.components.lists import plans_list
from app.shared.layouts.page import page


def plans_page() -> rx.Component:
    """Plans management page."""
    return page(plans_list(), header=plans_header())
