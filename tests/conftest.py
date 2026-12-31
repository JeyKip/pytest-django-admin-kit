"""Fixtures shared by the suite: the users and products every page is tested with.

These are the test project's own. Nothing here reaches a project that installs the
package; the only fixtures it ships are the ones `django_admin_kit.plugin` registers.
Every user belongs to Django's default `auth.User`; `test_custom_user.py` overrides the
ones it needs against a model with no `username`.
"""

import datetime

import pytest
from django.contrib.auth.models import Permission, User

from django_admin_kit.tools import PageTools
from project.shop.models import Category, Feed, Order, Product


def grant(user, *codenames):
    permissions = list(Permission.objects.filter(codename__in=codenames))
    assert len(permissions) == len(codenames), f"unknown permission among {codenames}"
    user.user_permissions.add(*permissions)


@pytest.fixture
def page_tools(admin_ui_urls, admin_ui_normalizers, admin_ui_widgets):
    """What ``admin_ui`` hands its pages, for the tests that build a page themselves."""
    return PageTools(admin_ui_urls, admin_ui_normalizers, admin_ui_widgets)


@pytest.fixture
def left_for():
    """The message a page gives when read after the browser moved on to ``path``."""
    return lambda path: (
        f"The browser no longer shows this page; it is at {path}. "
        "Read the page it shows now, such as a submission's result.page."
    )


@pytest.fixture
def superuser(db):
    return User.objects.create_superuser(username="alice", password="pw")


@pytest.fixture
def product_viewer(db):
    """May look at products and nothing else."""
    user = User.objects.create_user(username="vera", is_staff=True)
    grant(user, "view_product")
    return user


@pytest.fixture
def product_editor(db):
    """May look at and change products, but neither add nor delete one."""
    user = User.objects.create_user(username="eve", is_staff=True)
    grant(user, "view_product", "change_product")
    return user


@pytest.fixture
def order_viewer(db):
    """May look at orders, with their lines and deliveries, and nothing else."""
    user = User.objects.create_user(username="olga", is_staff=True)
    grant(user, "view_order", "view_orderline", "view_delivery")
    return user


@pytest.fixture
def line_editor(db):
    """May change orders and the lines they have, but not add or delete lines."""
    user = User.objects.create_user(username="lena", is_staff=True)
    grant(user, "change_order", "change_orderline")
    return user


@pytest.fixture
def product_adder(db):
    """May add products and nothing else, which lists the model on the index without a
    link and is not enough to open its changelist."""
    user = User.objects.create_user(username="adam", is_staff=True)
    grant(user, "add_product")
    return user


@pytest.fixture
def outsider(db):
    """Staff, so the admin opens, but with no permission on anything."""
    return User.objects.create_user(username="otto", is_staff=True)


@pytest.fixture
def customer(db):
    """Not staff, so the admin must refuse them."""
    return User.objects.create_user(username="carol", password="pw")


@pytest.fixture
def passwordless_staff(db):
    """The case a password-based login cannot serve: single sign-on users."""
    user = User.objects.create_user(username="bruno", is_staff=True)
    user.set_unusable_password()
    user.save()
    return user


@pytest.fixture
def tools_category(db):
    return Category.objects.create(name="Tools")


@pytest.fixture
def toys_category(db):
    """A second category next to `tools_category`, for a field that takes several."""
    return Category.objects.create(name="Toys")


@pytest.fixture
def widget_product(db):
    return Product.objects.create(name="Widget", sku="SKU-1", price="10.00")


@pytest.fixture
def bolt_product(db):
    """A product named Bolt, next to `widget_product`, for a field that chooses among products."""
    return Product.objects.create(name="Bolt", sku="SKU-Bolt", price="10.00")


@pytest.fixture
def nut_product(db):
    """A product named Nut, next to `widget_product`, for a field that chooses among products."""
    return Product.objects.create(name="Nut", sku="SKU-Nut", price="10.00")


@pytest.fixture
def washer_product(db):
    """A product named Washer, next to `widget_product`, for a field that chooses among
    products."""
    return Product.objects.create(name="Washer", sku="SKU-Washer", price="10.00")


@pytest.fixture
def released_product(tools_category):
    """A product with every field filled in, so each one has a value to read."""
    return Product.objects.create(
        name="Widget",
        sku="SKU-1",
        price="10.00",
        released_on=datetime.date(2026, 1, 15),
        category=tools_category,
    )


@pytest.fixture
def feed(db):
    return Feed.objects.create(source="catalog.csv")


@pytest.fixture
def refreshed_feed(db):
    """A feed that has been refreshed, so its admin keeps the mode from changing."""
    return Feed.objects.create(
        source="refreshed.csv",
        refreshed_at=datetime.datetime(2026, 1, 15, 9, 30, tzinfo=datetime.timezone.utc),
    )


@pytest.fixture
def order(db):
    """An order without lines or deliveries, whose inlines a test fills."""
    return Order.objects.create(reference="A-100")


@pytest.fixture
def products(bolt_product, nut_product, washer_product):
    """The bolt, the nut and the washer, in the order the admin lists them, by name."""
    return [bolt_product, nut_product, washer_product]
