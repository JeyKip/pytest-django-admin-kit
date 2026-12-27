"""The cells a changelist lets the user edit in place, the ones its admin's `list_editable` names,
read through the widget classes as a form's fields are."""

import django
import pytest

from django_admin_kit.fields import ControlField, FieldChoice
from django_admin_kit.rows import ChangelistField, RowFields
from project.shop.admin import ProductAdmin
from project.shop.models import Product

# The blank option of a select, which Django 6.1 labels differently.
BLANK = ("", "- Select an option -" if django.VERSION >= (6, 1) else "---------")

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


@pytest.fixture
def editable_product_changelist(monkeypatch):
    """Lets the user edit a text, a number, a boolean, a date and a relation on the product
    changelist."""
    monkeypatch.setattr(ProductAdmin, "list_display", (*ProductAdmin.list_display, "category"))
    monkeypatch.setattr(ProductAdmin, "list_editable", tuple(EDITABLE_COLUMNS))


def test_a_changelist_without_list_editable_has_no_row_form(admin_ui, superuser, product):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    assert page.editable_columns == []
    assert page.rows[0].form is None


@pytest.mark.usefixtures("editable_product_changelist")
def test_the_editable_columns_are_listed_in_the_order_shown(admin_ui, superuser, product):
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
def test_a_viewer_gets_no_row_form(admin_ui, product_viewer, product):
    """Django draws the controls only for a user who may change the records."""
    admin_ui.login(product_viewer)

    page = admin_ui.list(Product)

    assert page.editable_columns == []
    assert page.rows[0].form is None


@pytest.mark.usefixtures("editable_product_changelist")
@pytest.mark.parametrize(("column", "expected"), CELL_VALUES.values(), ids=CELL_VALUES.keys())
def test_an_editable_cell_reads_what_its_control_holds(
    admin_ui, superuser, released, column, expected
):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    field = page.rows[0].form.fields[column]
    assert field.editable
    assert field.value == expected


@pytest.mark.usefixtures("editable_product_changelist")
def test_an_editable_relation_reads_the_option_chosen(admin_ui, superuser, released, category):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    field = page.rows[0].form.fields["category"]
    assert field.value == FieldChoice(str(category.pk), "Tools")
    assert field.choices == [BLANK, (str(category.pk), "Tools")]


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
def test_an_editable_cell_has_no_required_or_help_text(admin_ui, superuser, product):
    """The changelist shows neither, so the field has neither to read."""
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    field = page.rows[0].form.fields["sku"]
    assert isinstance(field, ChangelistField)
    assert isinstance(field, ControlField)
    assert not hasattr(field, "required")
    assert not hasattr(field, "help_text")


@pytest.mark.usefixtures("editable_product_changelist")
def test_a_row_form_refuses_a_column_that_is_not_editable(admin_ui, superuser, product):
    admin_ui.login(superuser)

    page = admin_ui.list(Product)

    with pytest.raises(KeyError) as raised:
        page.rows[0].form.fields["name"]

    assert raised.value.args[0] == (
        "The row has no editable column named 'name'. Editable columns: "
        "'sku', 'price', 'is_active', 'released_on', 'category'."
    )
