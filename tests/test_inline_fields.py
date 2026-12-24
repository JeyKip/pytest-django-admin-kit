"""The fields of an inline form, read and filled the way the fields of the page's own form are,
by their name without the form's prefix."""

import datetime

import django
import pytest
from django import forms
from django.contrib import admin
from django.db.models import CharField
from django.utils.safestring import mark_safe

from django_admin_kit.normalize import Normalizers
from project.shop import rules
from project.shop.admin import (
    CollapsedOrderLineInline,
    DeliveryInline,
    OrderAdmin,
    OrderLineInline,
)
from project.shop.models import Delivery, Order, OrderLine, Product

# The stacked inline of an order, which edits its deliveries.
DELIVERIES = "delivery_set"

# The delivery form as the admin lays it out: the model's fields, then the fields it renders
# only.
FIELDS = ["address", "shipped_on", "service", "tracking", "signed_by"]

# The tabular inline of an order, which edits its lines, and the fields of its form.
LINES = "lines"
LINE_FIELDS = ["product", "quantity", "note", "stock"]

# The blank option Django puts first in a select.
BLANK = ("", "- Select an option -" if django.VERSION >= (6, 1) else "---------")

# Rules that say which rule read a value, for the tests about rendered-only fields.
TAGGED = Normalizers(
    {"empty": rules.empty, "date": rules.date, "link": rules.link, "text": rules.text}
)


class StackedLineInline(admin.StackedInline):
    """Draws the order lines one under another, so a stacked form has a related object."""

    model = OrderLine


class CollapsedStackedLineInline(admin.StackedInline):
    """Draws the order lines one under another in a collapsed inline, with the product in a
    collapsed fieldset of each form, so a related object is behind two toggles."""

    model = OrderLine
    classes = ("collapse",)
    fieldsets = (
        (None, {"fields": ("quantity", "note")}),
        ("Product", {"classes": ("collapse",), "fields": ("product",)}),
    )


class HiddenNoteLineInline(admin.TabularInline):
    """Posts the note in a hidden input, between two fields the user sees."""

    model = OrderLine
    fields = ("product", "note", "quantity")
    formfield_overrides = {CharField: {"widget": forms.HiddenInput}}  # noqa: RUF012


def is_collapsed(fieldset):
    """Whether the page shows ``fieldset`` collapsed. Before Django 5.1 the admin's script gives
    it the class "collapsed"; later versions draw it as a ``details`` that is not open."""
    return fieldset.evaluate(
        "f => f.classList.contains('collapsed')"
        " || f.querySelector(':scope > details:not([open])') !== null"
    )


def shelf(line):
    return "A1"


shelf.short_description = "Shelf number"


class FunctionLineInline(admin.TabularInline):
    """Shows what a function returns. The admin names the function's cell after it, but not
    the heading of its column."""

    model = OrderLine
    fields = ("product", shelf, "quantity")
    readonly_fields = (shelf,)


class ParagraphInput(forms.TextInput):
    """An input in a paragraph, the way the admin draws the input of a stored file."""

    def render(self, name, value, attrs=None, renderer=None):
        return mark_safe(f"<p>Currently: {super().render(name, value, attrs, renderer)}</p>")


class ParagraphLineInline(admin.TabularInline):
    """A field to fill whose input is in a paragraph, and two values to read: one with a
    control of its own in it, and one with markup the browser moves out of its paragraph."""

    model = OrderLine
    fields = ("note", "picker", "steps")
    readonly_fields = ("picker", "steps")
    formfield_overrides = {CharField: {"widget": ParagraphInput}}  # noqa: RUF012

    def picker(self, line):
        return mark_safe('Pick <input type="checkbox" name="pick">')

    def steps(self, line):
        return mark_safe("<ul><li>Pack</li> <li>Send</li></ul>")


@pytest.fixture
def order(db):
    return Order.objects.create(reference="A-100")


@pytest.fixture
def delivery(order):
    return Delivery.objects.create(
        order=order, address="1 Main Street", shipped_on=datetime.date(2026, 1, 15)
    )


@pytest.fixture
def order_line(order, product):
    return OrderLine.objects.create(order=order, product=product, quantity=2, note="Gift")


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
    assert not fields["signed_by"].editable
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


def test_a_tabular_form_lists_its_fields_by_name_in_the_admin_order(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    assert list(page.inlines[LINES].forms[0].fields) == LINE_FIELDS


def test_a_tabular_field_posts_under_the_form_prefix_and_its_name(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    field = page.inlines[LINES].forms[1].fields["quantity"]
    assert field.name == "quantity"
    assert field.html_name == "lines-1-quantity"


def test_a_tabular_field_has_the_label_of_its_column(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    fields = page.inlines[LINES].forms[0].fields
    assert [field.label for field in fields.values()] == ["Product", "Quantity", "Note", "Stock"]


def test_a_tabular_field_tells_whether_it_is_required(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    fields = page.inlines[LINES].forms[0].fields
    assert {name: field.required for name, field in fields.items()} == {
        "product": True,
        "quantity": True,
        "note": False,
        "stock": False,
    }


def test_a_tabular_field_has_the_help_text_of_its_column(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    fields = page.inlines[LINES].forms[0].fields
    assert fields["quantity"].help_text == "How many of the product."
    assert fields["note"].help_text == ""


def test_a_tabular_field_reads_what_its_control_holds(
    admin_ui, superuser, order, order_line, product
):
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    fields = page.inlines[LINES].forms[0].fields
    assert fields["product"].value == (str(product.pk), "Widget")
    assert fields["product"].choices == [BLANK, (str(product.pk), "Widget")]
    assert fields["quantity"].value == "2"
    assert fields["note"].value == "Gift"


def test_a_tabular_field_is_filled_the_way_a_user_would(admin_ui, superuser, product):
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    line_forms = page.inlines[LINES].forms

    line_forms[1].fields["product"].fill(product)
    line_forms[1].fields["quantity"].fill(5)
    line_forms[1].fields["note"].fill("Fragile")

    assert line_forms[1].fields["product"].value == (str(product.pk), "Widget")
    assert line_forms[1].fields["quantity"].value == "5"
    assert line_forms[1].fields["note"].value == "Fragile"
    assert line_forms[0].fields["note"].value == ""


@pytest.mark.parametrize("inline", [OrderLineInline, StackedLineInline], ids=["tabular", "stacked"])
def test_an_inline_field_is_given_the_related_object_added_in_a_popup(
    admin_ui, superuser, monkeypatch, inline
):
    monkeypatch.setattr(OrderAdmin, "inlines", (inline,))
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    field = page.inlines[LINES].forms[0].fields["product"]
    popup = field.add_related()
    popup.populate(name="Gadget", sku="SKU-2", price="5.00", released_on=datetime.date(2026, 1, 15))

    assert popup.save().success

    assert field.value == (str(Product.objects.get().pk), "Gadget")


def test_a_rendered_only_tabular_field_reads_as_the_admin_shows_it(
    admin_ui, superuser, order, order_line, product
):
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    saved, empty = (form.fields["stock"] for form in page.inlines[LINES].forms[:2])
    assert not saved.editable
    assert saved.value == "In stock"
    assert saved.links == [("In stock", f"/stock/{product.pk}/")]
    assert not empty.editable
    assert empty.value == "-"
    assert empty.links == []


@pytest.mark.parametrize("admin_ui_normalizers", [TAGGED])
def test_a_rendered_only_tabular_field_is_read_by_the_rules(admin_ui, superuser, order, order_line):
    admin_ui.login(superuser)

    page = admin_ui.edit(order)

    saved, empty = (form.fields["stock"] for form in page.inlines[LINES].forms[:2])
    assert saved.value == ("link", "In stock")
    assert empty.value == ("empty", "-")


def test_a_user_who_may_only_view_reads_every_tabular_field_as_rendered_only(
    admin_ui, order_viewer, order, order_line
):
    admin_ui.login(order_viewer)

    page = admin_ui.edit(order)

    fields = page.inlines[LINES].forms[0].fields
    assert not any(field.editable for field in fields.values())
    assert {name: field.value for name, field in fields.items()} == {
        "product": "Widget",
        "quantity": "2",
        "note": "Gift",
        "stock": "In stock",
    }


def test_a_tabular_field_the_admin_renders_hidden_is_left_out(admin_ui, superuser, monkeypatch):
    monkeypatch.setattr(OrderAdmin, "inlines", (HiddenNoteLineInline,))
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    fields = page.inlines[LINES].forms[0].fields
    assert {name: field.label for name, field in fields.items()} == {
        "product": "Product",
        "quantity": "Quantity",
    }


def test_a_tabular_field_rendered_by_a_function_has_the_label_of_its_column(
    admin_ui, superuser, monkeypatch
):
    monkeypatch.setattr(OrderAdmin, "inlines", (FunctionLineInline,))
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    fields = page.inlines[LINES].forms[0].fields
    assert {name: field.label for name, field in fields.items()} == {
        "product": "Product",
        "shelf": "Shelf number",
        "quantity": "Quantity",
    }


@pytest.mark.parametrize(
    ("name", "editable", "value"),
    [("note", True, ""), ("picker", False, "Pick"), ("steps", False, "Pack Send")],
    ids=["an input in a paragraph", "a value with a control in it", "a value with a list in it"],
)
def test_a_tabular_field_is_editable_only_when_the_cell_has_its_own_control(
    admin_ui, superuser, monkeypatch, name, editable, value
):
    """The admin doesn't mark a cell the user may only read. A cell is editable when it has a
    control named after the field, such as `lines-0-note`."""
    monkeypatch.setattr(OrderAdmin, "inlines", (ParagraphLineInline,))
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    field = page.inlines[LINES].forms[0].fields[name]
    assert field.editable is editable
    assert field.value == value


@pytest.mark.parametrize(
    ("prefix", "required"),
    [(LINES, {"product", "quantity"}), (DELIVERIES, {"address", "service"})],
    ids=["tabular", "stacked"],
)
def test_the_required_fields_of_an_inline_form_are_named_as_a_set(
    admin_ui, superuser, prefix, required
):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    assert page.inlines[prefix].forms[0].required_fields == required


@pytest.mark.parametrize(
    ("prefix", "optional"),
    [(LINES, {"note"}), (DELIVERIES, {"shipped_on"})],
    ids=["tabular", "stacked"],
)
def test_the_optional_fields_of_an_inline_form_leave_out_what_cannot_be_filled(
    admin_ui, superuser, prefix, optional
):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    assert page.inlines[prefix].forms[0].optional_fields == optional


@pytest.mark.parametrize(
    ("prefix", "readonly"),
    [(LINES, {"stock"}), (DELIVERIES, {"tracking", "signed_by"})],
    ids=["tabular", "stacked"],
)
def test_the_readonly_fields_of_an_inline_form_are_the_rendered_only_ones(
    admin_ui, superuser, prefix, readonly
):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    assert page.inlines[prefix].forms[0].readonly_fields == readonly


@pytest.mark.parametrize(
    ("prefix", "editable"),
    [
        (LINES, {"product", "quantity", "note"}),
        (DELIVERIES, {"address", "shipped_on", "service"}),
    ],
    ids=["tabular", "stacked"],
)
def test_the_editable_fields_of_an_inline_form_are_those_with_a_control(
    admin_ui, superuser, prefix, editable
):
    admin_ui.login(superuser)

    page = admin_ui.create(Order)

    assert page.inlines[prefix].forms[0].editable_fields == editable


@pytest.mark.parametrize(
    ("prefix", "fields"), [(LINES, LINE_FIELDS), (DELIVERIES, FIELDS)], ids=["tabular", "stacked"]
)
def test_every_field_of_an_inline_form_is_readonly_for_a_user_who_may_only_view(
    admin_ui, order_viewer, order, order_line, delivery, prefix, fields
):
    admin_ui.login(order_viewer)

    page = admin_ui.edit(order)

    form = page.inlines[prefix].forms[0]
    assert form.readonly_fields == set(fields)
    assert form.required_fields == set()
    assert form.optional_fields == set()
    assert form.editable_fields == set()


@pytest.mark.parametrize(
    ("inline", "prefix", "name", "value"),
    [
        (CollapsedOrderLineInline, LINES, "note", "Gift"),
        (DeliveryInline, DELIVERIES, "address", "3 High Street"),
    ],
    ids=["tabular", "stacked"],
)
def test_a_field_of_a_collapsed_inline_is_filled_once_the_inline_is_opened(
    admin_ui, superuser, monkeypatch, inline, prefix, name, value
):
    monkeypatch.setattr(OrderAdmin, "inlines", (inline,))
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    field = page.inlines[prefix].forms[0].fields[name]
    assert not field.native.is_visible()

    field.fill(value)

    assert field.native.is_visible()
    assert field.value == value


def test_a_field_behind_two_toggles_of_a_collapsed_stacked_inline_is_filled_once_both_open(
    admin_ui, superuser
):
    """The deliveries inline is collapsed, and the service is in a collapsed fieldset of it."""
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    field = page.inlines[DELIVERIES].forms[0].fields["service"]
    service_fieldset = field.native.locator("xpath=ancestor::fieldset[1]")
    inline_box = field.native.locator("xpath=ancestor::fieldset[2]")
    assert is_collapsed(inline_box)
    assert is_collapsed(service_fieldset)
    assert not field.native.is_visible()

    field.fill("express")

    assert not is_collapsed(inline_box)
    assert not is_collapsed(service_fieldset)
    assert field.native.is_visible()
    assert field.value == ("express", "Express")


@pytest.mark.parametrize(
    "inline", [CollapsedOrderLineInline, CollapsedStackedLineInline], ids=["tabular", "stacked"]
)
def test_a_collapsed_inline_field_is_given_the_related_object_added_in_a_popup(
    admin_ui, superuser, monkeypatch, inline
):
    """The tabular product is in a collapsed inline. The stacked one is in a collapsed fieldset
    of a collapsed inline."""
    monkeypatch.setattr(OrderAdmin, "inlines", (inline,))
    admin_ui.login(superuser)
    page = admin_ui.create(Order)
    field = page.inlines[LINES].forms[0].fields["product"]
    assert not field.native.is_visible()
    popup = field.add_related()
    popup.populate(name="Gadget", sku="SKU-2", price="5.00", released_on=datetime.date(2026, 1, 15))

    assert popup.save().success

    assert field.value == (str(Product.objects.get().pk), "Gadget")
