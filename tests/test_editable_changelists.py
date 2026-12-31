"""The cells a changelist lets the user edit in place, the ones its admin's `list_editable` names,
read through the widget classes as a form's fields are."""

import datetime
from decimal import Decimal

import pytest

from django_admin_kit.fields import ControlField, FieldChoice
from django_admin_kit.rows import ChangelistField, RowFields
from helpers import BLANK_CHOICE, product_names_shown
from project.shop.admin import ProductAdmin
from project.shop.models import Product

# The editable columns of the product changelist, in the order it shows them.
EDITABLE_COLUMNS = ["sku", "price", "is_active", "released_on", "category"]

# The released product's editable cells that show a value as text or as a checkbox, and what
# each one reads.
CELL_VALUES = {
    "a text input": ("sku", "SKU-1"),
    "a number input": ("price", "10.00"),
    "a checkbox": ("is_active", True),
    "a date input": ("released_on", "2026-01-15"),
}

# A new value for each of the widget product's editable cells that shows one as text or as a
# checkbox: what is filled in, then what the cell reads and what the database stores after saving.
FILLED_VALUES = {
    "a text input": ("sku", "SKU-9", "SKU-9", "SKU-9"),
    "a number input": ("price", "12.50", "12.50", Decimal("12.50")),
    "a checkbox": ("is_active", False, False, False),
    "a date input": ("released_on", "2026-02-01", "2026-02-01", datetime.date(2026, 2, 1)),
}

# A cell filled with a value the admin rejects, and the errors the cell then shows.
REJECTED_CELLS = {
    "a price with too many digits": (
        "price",
        "1234567.00",
        ["Ensure that there are no more than 8 digits in total."],
    ),
    "a required cell left empty": ("sku", "", ["This field is required."]),
}

# What the admin says after saving the cells of one row.
ONE_ROW_SAVED = "1 product was changed successfully."


@pytest.fixture
def editable_product_changelist(monkeypatch):
    """Lets the user edit a text, a number, a boolean, a date and a relation on the product
    changelist."""
    monkeypatch.setattr(ProductAdmin, "list_display", (*ProductAdmin.list_display, "category"))
    monkeypatch.setattr(ProductAdmin, "list_editable", tuple(EDITABLE_COLUMNS))


def test_a_changelist_without_list_editable_has_no_row_form(admin_ui, superuser, widget_product):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    assert page.editable_columns == []
    assert page.rows[0].form is None


@pytest.mark.usefixtures("editable_product_changelist")
def test_the_editable_columns_are_listed_in_the_order_shown(admin_ui, superuser, widget_product):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    assert page.editable_columns == EDITABLE_COLUMNS
    fields = page.rows[0].form.fields
    assert isinstance(fields, RowFields)
    assert list(fields) == EDITABLE_COLUMNS


@pytest.mark.usefixtures("editable_product_changelist")
def test_an_empty_changelist_has_no_editable_columns(admin_ui, superuser):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    assert page.editable_columns == []


@pytest.mark.usefixtures("editable_product_changelist")
def test_a_viewer_gets_no_row_form(admin_ui, product_viewer, widget_product):
    """Django draws the controls only for a user who may change the records."""
    admin_ui.login(product_viewer)

    page = admin_ui.list(Product)

    assert page.editable_columns == []
    assert page.rows[0].form is None


@pytest.mark.usefixtures("editable_product_changelist")
@pytest.mark.parametrize(("column", "expected"), CELL_VALUES.values(), ids=CELL_VALUES.keys())
def test_an_editable_cell_reads_what_its_control_holds(
    admin_ui, superuser, released_product, column, expected
):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    field = page.rows[0].form.fields[column]
    assert field.editable
    assert field.value == expected


@pytest.mark.usefixtures("editable_product_changelist")
def test_an_editable_relation_reads_the_option_chosen(
    admin_ui, superuser, released_product, tools_category
):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    field = page.rows[0].form.fields["category"]
    assert field.value == FieldChoice(str(tools_category.pk), "Tools")
    assert field.choices == [BLANK_CHOICE, (str(tools_category.pk), "Tools")]


@pytest.mark.usefixtures("editable_product_changelist")
def test_an_editable_cell_is_named_by_its_column_and_posts_with_its_row(
    admin_ui, superuser, products
):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    form = page.rows[1].form
    field = form.fields["price"]
    assert field.name == "price"
    assert field.html_name == "form-1-price"
    assert field.label == "Price"
    assert field.links == []
    assert field.errors == []
    assert repr(field) == "ChangelistField('price')"
    assert repr(form) == f"RowForm({EDITABLE_COLUMNS!r})"


@pytest.mark.usefixtures("editable_product_changelist")
def test_an_editable_cell_has_no_required_or_help_text(admin_ui, superuser, widget_product):
    """The changelist shows neither, so the field has neither to read."""
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    field = page.rows[0].form.fields["sku"]
    assert isinstance(field, ChangelistField)
    assert isinstance(field, ControlField)
    assert not hasattr(field, "required")
    assert not hasattr(field, "help_text")


@pytest.mark.usefixtures("editable_product_changelist")
def test_a_row_form_refuses_a_column_that_is_not_editable(admin_ui, superuser, widget_product):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    with pytest.raises(KeyError) as raised:
        page.rows[0].form.fields["name"]

    assert raised.value.args[0] == (
        "The row has no editable column named 'name'. Editable columns: "
        "'sku', 'price', 'is_active', 'released_on', 'category'."
    )


@pytest.mark.usefixtures("editable_product_changelist")
@pytest.mark.parametrize(("column", "expected"), CELL_VALUES.values(), ids=CELL_VALUES.keys())
def test_a_row_reads_an_editable_cell_as_what_its_control_holds(
    admin_ui, superuser, released_product, column, expected
):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    cell = page.rows[0][column]
    assert cell.value == expected
    assert cell.links == []


@pytest.mark.usefixtures("editable_product_changelist")
def test_a_changelist_matches_editable_columns_by_what_their_controls_hold(
    admin_ui, superuser, released_product, tools_category
):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    stored = {
        "name": "Widget",
        "sku": "SKU-1",
        "price": "10.00",
        "is_active": True,
        "released_on": "2026-01-15",
        "category": FieldChoice(str(tools_category.pk), "Tools"),
    }
    assert page.contains(stored)
    assert page.match([stored])


@pytest.mark.usefixtures("editable_product_changelist")
def test_the_read_only_columns_next_to_editable_ones_read_as_rendered(
    admin_ui, superuser, released_product
):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    row = page.rows[0]
    assert row["name"].value == "Widget"
    assert row["featured"].value is None
    assert row.object == released_product


@pytest.mark.usefixtures("editable_product_changelist")
def test_a_failed_match_shows_what_the_editable_cells_hold(admin_ui, superuser, released_product):
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    with pytest.raises(AssertionError) as raised:
        page.contains({"sku": "SKU-1", "price": "12.00"})

    assert str(raised.value) == "\n".join(
        [
            "Expected row:",
            "    {'sku': 'SKU-1', 'price': '12.00'}",
            "",
            "No matching row found.",
            "",
            "Actual rows:",
            "    {'sku': 'SKU-1', 'price': '10.00'}",
        ]
    )


@pytest.mark.usefixtures("editable_product_changelist")
@pytest.mark.parametrize(
    ("column", "filled", "read", "stored"), FILLED_VALUES.values(), ids=FILLED_VALUES.keys()
)
def test_a_filled_cell_is_saved_to_its_record(
    admin_ui, superuser, widget_product, column, filled, read, stored
):
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    page.rows[0].form.fields[column].fill(filled)
    result = page.save()

    assert result.success
    assert result.page is page
    assert result.page.messages == [("success", ONE_ROW_SAVED)]
    assert page.rows[0][column].value == read
    widget_product.refresh_from_db()
    assert getattr(widget_product, column) == stored


@pytest.mark.usefixtures("editable_product_changelist")
def test_a_filled_relation_is_saved_to_its_record(
    admin_ui, superuser, released_product, toys_category
):
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    page.rows[0].form.fields["category"].fill(toys_category.pk)
    page.save()

    assert page.rows[0]["category"].value == FieldChoice(str(toys_category.pk), "Toys")
    released_product.refresh_from_db()
    assert released_product.category == toys_category


@pytest.mark.usefixtures("editable_product_changelist")
def test_a_filled_cell_matches_before_it_is_saved(admin_ui, superuser, widget_product):
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    page.rows[0].form.fields["price"].fill("12.50")

    assert page.contains({"name": "Widget", "price": "12.50"})
    widget_product.refresh_from_db()
    assert widget_product.price == Decimal("10.00")


@pytest.mark.usefixtures("editable_product_changelist")
def test_saving_updates_every_row_filled(admin_ui, superuser, products):
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    page.rows[0].form.populate(price="1.00")
    page.rows[2].form.populate({"price": "3.00", "is_active": False})
    result = page.save()

    assert result.page.messages == [("success", "2 products were changed successfully.")]
    assert page.match(
        [
            {"name": "Bolt", "price": "1.00", "is_active": True},
            {"name": "Nut", "price": "10.00", "is_active": True},
            {"name": "Washer", "price": "3.00", "is_active": False},
        ]
    )
    stored = list(Product.objects.values_list("name", "price", "is_active"))
    assert stored == [
        ("Bolt", Decimal("1.00"), True),
        ("Nut", Decimal("10.00"), True),
        ("Washer", Decimal("3.00"), False),
    ]


@pytest.mark.usefixtures("editable_product_changelist")
def test_populating_a_row_reads_its_source_by_column_name_and_a_keyword_wins(
    admin_ui, superuser, widget_product
):
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    page.rows[0].form.populate({"sku": "SKU-9", "price": "12.50"}, price="15.00")
    page.save()

    widget_product.refresh_from_db()
    assert widget_product.sku == "SKU-9"
    assert widget_product.price == Decimal("15.00")


@pytest.mark.usefixtures("editable_product_changelist")
def test_populating_a_row_leaves_a_column_that_is_not_editable_alone(
    admin_ui, superuser, widget_product
):
    """The SKU is saved, so the row was filled and only the read-only name was passed over."""
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    page.rows[0].form.populate({"name": "Gadget", "sku": "SKU-9"})
    page.save()

    widget_product.refresh_from_db()
    assert widget_product.name == "Widget"
    assert widget_product.sku == "SKU-9"


@pytest.mark.usefixtures("editable_product_changelist")
def test_populating_a_row_from_an_instance_reads_it_by_attribute(
    admin_ui, superuser, widget_product, tools_category
):
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    source = Product(
        sku="SKU-9",
        price=Decimal("12.50"),
        is_active=False,
        released_on=datetime.date(2026, 2, 1),
        category=tools_category,
    )
    page.rows[0].form.populate(source)
    page.save()

    assert page.rows[0].form.fields["category"].value == FieldChoice(
        str(tools_category.pk), "Tools"
    )
    widget_product.refresh_from_db()
    assert widget_product.sku == "SKU-9"
    assert widget_product.price == Decimal("12.50")
    assert widget_product.is_active is False
    assert widget_product.released_on == datetime.date(2026, 2, 1)
    assert widget_product.category == tools_category


@pytest.mark.parametrize(
    "fixture",
    ["widget_product", "editable_product_changelist"],
    ids=["without list_editable", "without rows"],
)
def test_a_changelist_without_editable_cells_to_save_refuses_to_save(
    request, admin_ui, superuser, fixture
):
    request.getfixturevalue(fixture)
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    with pytest.raises(LookupError) as raised:
        page.save()

    assert str(raised.value) == "The changelist has no editable cells to save."


@pytest.mark.usefixtures("editable_product_changelist")
@pytest.mark.parametrize(
    ("column", "filled", "errors"), REJECTED_CELLS.values(), ids=REJECTED_CELLS.keys()
)
def test_a_rejected_cell_shows_its_errors_and_what_was_sent(
    admin_ui, superuser, widget_product, column, filled, errors
):
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    page.rows[0].form.fields[column].fill(filled)
    result = page.save()

    assert not result.success
    assert result.page is page
    assert page.errors.banner == "Please correct the error below."
    assert page.errors.non_form == []
    form = page.rows[0].form
    assert form.errors.non_field == []
    assert form.errors.fields == {column: errors}
    assert form.fields[column].errors == errors
    assert form.fields[column].value == filled
    stored = Product.objects.get(pk=widget_product.pk)
    assert (stored.sku, stored.price) == ("SKU-1", Decimal("10.00"))


@pytest.mark.usefixtures("editable_product_changelist")
def test_rows_given_the_same_unique_value_show_errors_above_the_rows_and_in_the_later_row(
    admin_ui, superuser, products
):
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    page.rows[0].form.fields["sku"].fill("SKU-9")
    page.rows[1].form.fields["sku"].fill("SKU-9")
    page.save()

    assert page.errors.banner == "Please correct the errors below."
    assert page.errors.non_form == ["Please correct the duplicate data for sku."]
    assert page.rows[0].form.errors.non_field == []
    assert page.rows[1].form.errors.non_field == ["Please correct the duplicate values below."]
    assert page.rows[1].form.errors.fields == {}
    assert product_names_shown(page) == ["Bolt", "Nut", "Washer"]
    assert page.rows[1].form.fields["sku"].html_name == "form-1-sku"


@pytest.mark.usefixtures("editable_product_changelist")
def test_a_changelist_the_admin_has_not_rejected_shows_no_errors(
    admin_ui, superuser, widget_product
):
    admin_ui.login(superuser)
    page = admin_ui.list(Product)

    assert not page.errors
    assert repr(page.errors) == "ChangelistErrors(banner='', non_form=[])"
    assert not page.rows[0].form.errors
    assert repr(page.rows[0].form.errors) == "FormErrors(non_field=[], fields={})"
