import reflex as rx

from app.features.users.components.headers import users_header
from app.features.users.components.lists import users_list
from app.shared.layouts.page import page


def users_page() -> rx.Component:
    """Users management page."""
    return page(users_list(), header=users_header())
