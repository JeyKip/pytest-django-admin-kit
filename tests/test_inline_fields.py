"""The fields of an inline form, read and filled the way the fields of the page's own form are,
by their name without the form's prefix."""

import datetime

import pytest

from django_admin_kit.normalize import Normalizers
from project.shop import rules
from project.shop.admin import OrderAdmin, OrderLineInline
from project.shop.models import Delivery, Order

# The stacked inline of an order, which edits its deliveries.
DELIVERIES = "delivery_set"

# The delivery form as the admin lays it out: the model's fields, then the fields it renders
# only.
FIELDS = ["address", "shipped_on", "service", "tracking", "signed_by"]

# Rules that say which rule read a value, for the tests about rendered-only fields.
TAGGED = Normalizers(
    {"empty": rules.empty, "date": rules.date, "link": rules.link, "text": rules.text}
)


@pytest.fixture
def order(db):
    return Order.objects.create(reference="A-100")


@pytest.fixture
def delivery(order):
    return Delivery.objects.create(
        order=order, address="1 Main Street", shipped_on=datetime.date(2026, 1, 15)
    )


@pytest.fixture
def closed_order(db):
    order = Order.objects.create(reference="A-200", closed=True)
    Delivery.objects.create(order=order, address="2 Side Street")
    return order


def test_a_stacked_form_lists_its_fields_by_name_in_the_admin_order(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    assert list(page.inlines[DELIVERIES].forms[0].fields) == FIELDS


def test_a_field_posts_under_the_form_prefix_and_its_name(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    field = page.inlines[DELIVERIES].forms[1].fields["address"]
    assert field.name == "address"
    assert field.html_name == "delivery_set-1-address"


def test_a_field_of_the_page_own_form_posts_under_its_name(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    field = page.fields["reference"]
    assert field.name == "reference"
    assert field.html_name == "reference"


def test_a_stacked_field_has_its_label(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    fields = page.inlines[DELIVERIES].forms[0].fields
    assert fields["address"].label == "Address"
    assert fields["shipped_on"].label == "Shipped on"


def test_a_stacked_field_tells_whether_it_is_required(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    fields = page.inlines[DELIVERIES].forms[0].fields
    assert fields["address"].required
    assert not fields["shipped_on"].required


def test_a_stacked_field_has_its_help_text(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    fields = page.inlines[DELIVERIES].forms[0].fields
    assert fields["address"].help_text == "Where the parcel goes."
    assert fields["shipped_on"].help_text == ""


def test_a_stacked_field_reads_what_its_control_holds(admin_ui, superuser, order, delivery):
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    fields = page.inlines[DELIVERIES].forms[0].fields
    assert fields["address"].value == "1 Main Street"
    assert fields["shipped_on"].value == "2026-01-15"
    assert fields["service"].value == ("standard", "Standard")
    assert fields["service"].choices == [("standard", "Standard"), ("express", "Express")]


def test_a_stacked_field_is_filled_the_way_a_user_would(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    fields = page.inlines[DELIVERIES].forms[0].fields

    fields["address"].fill("3 High Street")
    fields["shipped_on"].fill(datetime.date(2026, 2, 1))
    fields["service"].fill("express")

    assert fields["address"].value == "3 High Street"
    assert fields["shipped_on"].value == "2026-02-01"
    assert fields["service"].value == ("express", "Express")


def test_filling_a_field_of_one_form_leaves_the_same_field_of_another_alone(admin_ui, superuser):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    forms = page.inlines[DELIVERIES].forms

    forms[1].fields["address"].fill("3 High Street")

    assert forms[0].fields["address"].value == ""
    assert forms[1].fields["address"].value == "3 High Street"


def test_a_rendered_only_stacked_field_reads_as_the_admin_shows_it(
    admin_ui, superuser, order, delivery
):
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    fields = page.inlines[DELIVERIES].forms[0].fields
    assert not fields["tracking"].editable
    assert fields["tracking"].value == "Track"
    assert fields["tracking"].links == [("Track", f"/track/{delivery.pk}/")]
    assert fields["signed_by"].value == "(not yet)"


@pytest.mark.parametrize("admin_ui_normalizers", [TAGGED])
def test_a_rendered_only_stacked_field_is_read_by_the_rules(admin_ui, superuser, order, delivery):
    """The empty value is the inline's own text for one, not the site's."""
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    fields = page.inlines[DELIVERIES].forms[0].fields
    assert fields["tracking"].value == ("link", "Track")
    assert fields["signed_by"].value == ("empty", "(not yet)")


@pytest.mark.parametrize("admin_ui_normalizers", [TAGGED])
def test_an_inline_get_inlines_swaps_in_is_read_with_the_empty_text_of_the_one_it_replaced(
    admin_ui, superuser, closed_order
):
    """A closed order shows its deliveries through `ArchivedDeliveryInline`, which shows the
    site's "-" for an empty value. It posts under the prefix of `DeliveryInline`, the one in the
    order admin's `inlines`, so the package reads it with that one's "(not yet)", and the empty
    values aren't read by the empty rule. This is a known limit: the package has no request to
    call `get_inlines()` with."""
    admin_ui.login(superuser)

    page = admin_ui.edit(closed_order)

    fields = page.inlines[DELIVERIES].forms[0].fields
    assert fields["shipped_on"].value == ("date", "-")
    assert fields["signed_by"].value == ("text", "-")


@pytest.mark.parametrize("admin_ui_normalizers", [TAGGED])
def test_an_inline_for_a_relation_inlines_does_not_list_is_read_with_the_site_empty_text(
    admin_ui, superuser, closed_order, monkeypatch
):
    """With the deliveries left out of the order admin's `inlines`, the package finds no class
    for them. It reads their empty values by the text the site shows for one, which is what
    `ArchivedDeliveryInline` shows. The inline's model is still found, so a date field is read
    by its rule."""
    monkeypatch.setattr(OrderAdmin, "inlines", (OrderLineInline,))
    admin_ui.login(superuser)

    page = admin_ui.edit(closed_order)

    fields = page.inlines[DELIVERIES].forms[0].fields
    assert fields["shipped_on"].value == ("empty", "-")
    assert fields["signed_by"].value == ("empty", "-")


@pytest.mark.parametrize("admin_ui_normalizers", [TAGGED])
def test_a_rendered_only_date_in_an_inline_is_read_as_a_date(
    admin_ui, order_viewer, order, delivery
):
    admin_ui.login(order_viewer)

    page = admin_ui.edit(order)

    assert page.inlines[DELIVERIES].forms[0].fields["shipped_on"].value == (
        "date",
        "Jan. 15, 2026",
    )


def test_a_user_who_may_only_view_reads_every_inline_field_as_rendered_only(
    admin_ui, order_viewer, order, delivery
):
    admin_ui.login(order_viewer)

    page = admin_ui.edit(order)

    fields = page.inlines[DELIVERIES].forms[0].fields
    assert not any(field.editable for field in fields.values())
    assert {name: field.value for name, field in fields.items()} == {
        "address": "1 Main Street",
        "shipped_on": "Jan. 15, 2026",
        "service": "Standard",
        "tracking": "Track",
        "signed_by": "(not yet)",
    }
