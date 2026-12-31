"""The rows of a changelist and the cells in them.

A cell is addressed by the name its column is configured with, never by the label
shown over it, and a row by its position. A cell is a rendered value, as the
``rendered`` module reads one, that also knows its column.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Callable, Dict, Iterator

from django.contrib.admin import ModelAdmin
from django.contrib.admin.utils import unquote
from django.db.models import Model
from django.urls import Resolver404, resolve
from playwright.sync_api import Error as BrowserError
from playwright.sync_api import Locator, Page

from ._html import css_classes
from .errors import FormErrors
from .fields import ControlField, _populate
from .normalize import Normalizers
from .rendered import Link, RenderedValue, display_text
from .urls import AdminUrls, model_admin

if TYPE_CHECKING:
    from .widgets import Widgets

# What selecting a row says on a changelist without an action bar, which has no checkboxes.
NO_ACTIONS = "The changelist offers no actions, so its rows can't be selected."

# The names the controls in each of a row's cells post, skipping the checkbox Django adds for
# actions as the row's cells do. One browser call for the whole row, since a row is read often.
_CONTROL_NAMES = """row => Array.from(row.querySelectorAll(":scope > th, :scope > td"))
    .filter(cell => !cell.classList.contains("action-checkbox"))
    .map(cell => Array.from(cell.querySelectorAll("[name]"), control => control.name))"""


class Cell(RenderedValue):
    """One cell of a changelist row."""

    def __init__(
        self,
        element: Locator,
        column: str,
        *,
        check: Callable[[], None],
        normalizers: Normalizers,
        model_admin: ModelAdmin,
    ) -> None:
        super().__init__(
            element, column, check=check, normalizers=normalizers, model_admin=model_admin
        )
        self._column = column

    @property
    def column(self) -> str:
        """The configured name of the column the cell is in."""
        return self._column

    @property
    def empty_display(self) -> str:
        """The text the admin shows here for a value it has none of: the column's own, when
        it is a method or a callable that sets one, else the model admin's or the site's."""
        function = None if self.field is not None else self._display_function()
        if function is not None and hasattr(function, "empty_value_display"):
            return display_text(function.empty_value_display)
        return super().empty_display

    def _display_function(self) -> Any:
        """What the admin calls to render the column, looked up as the admin looks it up: a
        callable in ``list_display``, then the model admin's attribute, then the model's."""
        for entry in self._model_admin.list_display:
            if callable(entry) and getattr(entry, "__name__", None) == self._column:
                return entry
        if hasattr(self._model_admin, self._column):
            return getattr(self._model_admin, self._column)
        return getattr(self._model_admin.model, self._column, None)


class Row:
    """One row of a changelist, indexable by column name or position.

    The columns are the ones the changelist had when the row was read. A project whose
    ``list_display`` changes with the query string reads its rows again after filtering.
    ``popup`` is the popup the changelist is in, when a field opened it to choose a row from.
    ``language`` is the one the page was rendered in, and ``widgets`` read the controls of
    the row's editable cells.
    """

    def __init__(
        self,
        element: Locator,
        index: int,
        *,
        columns: list[str],
        model: type[Model],
        urls: AdminUrls,
        check: Callable[[], None],
        normalizers: Normalizers,
        language: str,
        widgets: Widgets,
        popup: Page | None = None,
    ) -> None:
        self._element = element
        self._index = index
        self._columns = columns
        self._model = model
        self._urls = urls
        self._check = check
        self._normalizers = normalizers
        self._language = language
        self._widgets = widgets
        self._popup = popup

    @property
    def index(self) -> int:
        """The row's 0-based position in the changelist.

        The row is that position, not a record: every read goes to whichever row the page
        shows there now, so once the changelist is filtered or sorted it may be another one.
        """
        return self._index

    @property
    def native(self) -> Locator:
        """The row element, unwrapped, for anything the package does not model."""
        return self._element

    @property
    def object(self) -> Any:
        """The instance behind the row, where the changelist links to its change page.

        ``None`` for a row without such a link, as under ``list_display_links = None``.
        The database is asked each time, so the instance is as it is stored now.
        """
        opts = self._model._meta
        for cell in self._cells:
            for link in cell.links:
                try:
                    match = resolve(link.href.path)
                except Resolver404:
                    continue
                if (
                    match.namespace == self._urls.site.name
                    and match.url_name == f"{opts.app_label}_{opts.model_name}_change"
                ):
                    return self._model._default_manager.get(pk=unquote(match.kwargs["object_id"]))
        return None

    @property
    def form(self) -> RowForm | None:
        """The form of the row's editable cells, or ``None`` for a row without any, as on a
        changelist without ``list_editable``, Django's default.

        The cells are the ones the page draws a control in, so this follows what the admin
        renders rather than its ``list_editable``: a popup, for one, draws none.
        """
        fields = self._editable_fields(self._cell_elements())
        if not fields:
            return None
        return RowForm(fields, errors=FormErrors(self._non_field_error_items, lambda: fields))

    @property
    def selected(self) -> bool:
        """Whether the row's checkbox for actions is checked.

        ``False`` on a changelist that offers no actions, since its rows have no checkbox.
        """
        box = self._box()
        return box.count() > 0 and box.is_checked()

    def select(self) -> None:
        """Check the row's checkbox for actions, which loads nothing.

        Nothing changes when the row is already selected. A changelist that offers no actions
        has no checkbox, so this raises ``LookupError``.
        """
        self._offered_box().check()

    def deselect(self) -> None:
        """Uncheck the row's checkbox for actions, which loads nothing.

        Nothing changes when the row isn't selected. A changelist that offers no actions has no
        checkbox, so this raises ``LookupError``.
        """
        self._offered_box().uncheck()

    def choose(self) -> None:
        """Click the row's link in the popup ``choose_related()`` opened, which closes the popup
        and puts the row's object in the field the popup was opened from.

        A row of any other changelist, and one without a link, raise ``LookupError``.
        """
        self._check()
        if self._popup is None:
            raise LookupError(
                "The changelist was not opened from a field, so its rows can't be chosen."
            )
        # Each column that links to the object has such a link.
        link = self._element.locator("a[data-popup-opener]").first
        if not link.count():
            raise LookupError("The row has no link, so it can't be chosen.")
        try:
            with self._popup.expect_event("close"):
                link.click()
        except BrowserError:
            # Sometimes the popup closes before the click ends. Playwright then raises an error,
            # but the row was chosen. Any other error is a real one.
            if not self._popup.is_closed():
                raise

    def __len__(self) -> int:
        return len(self._cells)

    def __iter__(self) -> Iterator[Cell]:
        return iter(self._cells)

    def __getitem__(self, key: int | str) -> Cell:
        if isinstance(key, int):
            return self._cells[key]
        try:
            return self._cells[self._columns.index(key)]
        except ValueError:
            raise KeyError(
                f"The row has no column named {key!r}. Columns: "
                f"{', '.join(repr(name) for name in self._columns)}."
            ) from None

    def _box(self) -> Locator:
        self._check()
        return self._element.locator(":scope > td.action-checkbox input.action-select")

    def _offered_box(self) -> Locator:
        box = self._box()
        if not box.count():
            raise LookupError(NO_ACTIONS)
        return box

    @property
    def _cells(self) -> list[Cell]:
        admin = model_admin(self._urls.site, self._model)
        elements = self._cell_elements()
        editable_fields = self._editable_fields(elements)
        cells: list[Cell] = []
        for element, column in zip(elements, self._columns):
            arguments: dict[str, Any] = {
                "check": self._check,
                "normalizers": self._normalizers,
                "model_admin": admin,
            }
            if column in editable_fields:
                control = editable_fields[column]
                cells.append(_EditableCell(element, column, control=control, **arguments))
            else:
                cells.append(Cell(element, column, **arguments))
        return cells

    def _editable_fields(self, cells: list[Locator]) -> RowFields:
        """The fields of the ``cells`` that hold a control posting under their column's name,
        by column name."""
        admin = model_admin(self._urls.site, self._model)
        names = self._element.evaluate(_CONTROL_NAMES)
        fields = RowFields()
        for cell, column, posted in zip(cells, self._columns, names):
            html_name = f"form-{self._index}-{column}"
            # Some controls add to the name, such as "_0" for the date of a date and time.
            if not any(name == html_name or name.startswith(f"{html_name}_") for name in posted):
                continue
            fields[column] = ChangelistField(
                cell,
                column,
                header=self._header(column),
                language=self._language,
                check=self._check,
                normalizers=self._normalizers,
                model_admin=admin,
                widgets=self._widgets,
                html_name=html_name,
            )
        return fields

    def _cell_elements(self) -> list[Locator]:
        self._check()
        # The row's own cells line up with the columns by position once the
        # checkbox Django adds for actions is skipped, as the headers skip its
        # header cell.
        cells = self._element.locator(":scope > th, :scope > td").all()
        return [cell for cell in cells if "action-checkbox" not in css_classes(cell)]

    def _non_field_error_items(self) -> Locator:
        """The items of the errors the row's form shows as a whole. Django draws them in a row
        of their own before this one, with one cell across the table."""
        self._check()
        errors_row = self._element.locator("xpath=preceding-sibling::tr[1]")
        return errors_row.locator(":scope > td[colspan] > ul.errorlist > li")

    def _header(self, column: str) -> Locator:
        """The heading over ``column``, in the table the row is in."""
        table = self._element.locator("xpath=ancestor::table[1]")
        return table.locator(f"thead th.column-{column}")


class RowForm:
    """The form of a changelist row's editable cells, the ones ``list_editable`` names.

    ``fields`` are the cells' fields by column name, and ``errors`` the form's validation
    errors.
    """

    def __init__(self, fields: RowFields, *, errors: FormErrors) -> None:
        self._fields = fields
        self._errors = errors

    @property
    def fields(self) -> RowFields:
        """The row's editable cells as fields, by column name, in the order of the columns.

        Asking for a column that isn't editable raises ``KeyError`` listing the ones that are.
        """
        return self._fields

    @property
    def errors(self) -> FormErrors:
        """The validation errors the row shows after a save the admin rejected: its own as a
        whole, and those of each editable cell. None until the admin rejects a save.

        A rejected save shows every cell as it was sent, so a cell reads what was filled in.
        """
        return self._errors

    def populate(self, source: Any = None, /, **values: Any) -> None:
        """Fill the row's editable cells from ``source``, from ``values``, or from both, by the
        rules of ``FormPage.populate``. Nothing is saved until ``ChangelistPage.save()``.

        ``source`` is a dictionary read by column name, or any object read by attribute, such
        as an instance of the changelist's model. A keyword wins over the source for its
        column, and a name the row has no editable cell for fills nothing. There is no ``mode``,
        since the changelist doesn't show which cells are required.
        """
        _populate(self._fields, source, values)

    def __repr__(self) -> str:
        return f"RowForm({list(self._fields)!r})"


class ChangelistField(ControlField):
    """An editable cell of a changelist row, read through the widget classes as a form's
    fields are.

    It has no ``required`` and no ``help_text``, since the changelist shows neither: Django
    marks no column as required, and only a rejected save shows that a cell needed a value.
    Its label is the text of ``header``, the heading over its column, and it posts as
    ``form-<row>-<column>``. The other arguments are the ones ``ControlField`` takes.
    """

    def __init__(self, element: Locator, name: str, *, header: Locator, **arguments: Any) -> None:
        super().__init__(element, name, **arguments)
        self._header = header

    @property
    def _label(self) -> Locator:
        # The heading also holds the sorting controls, so only its text is the label.
        return self._header.locator("div.text")

    def __repr__(self) -> str:
        return f"ChangelistField({self._name!r})"


class RowFields(Dict[str, ChangelistField]):
    """The editable cells of a changelist row as fields, by column name, in the order of the
    columns.

    A plain dict, like ``Fields``. Only a miss says more than a bare ``KeyError`` would.
    """

    def __missing__(self, key: str) -> ChangelistField:
        raise KeyError(
            f"The row has no editable column named {key!r}. Editable columns: "
            f"{', '.join(repr(name) for name in self)}."
        )


class _EditableCell(Cell):
    """A cell of an editable column, which holds a control rather than a value the admin
    rendered. It reads as what the control holds, so matching a row compares a pattern with
    that. ``control`` is the cell's field in the row's form, and the other arguments are the
    ones ``Cell`` takes."""

    def __init__(
        self, element: Locator, column: str, *, control: ChangelistField, **arguments: Any
    ) -> None:
        super().__init__(element, column, **arguments)
        self._control = control

    @property
    def value(self) -> Any:
        """What the cell's control holds, read through the widget classes as
        ``ChangelistField.value`` reads it."""
        return self._control.value

    @property
    def links(self) -> list[Link]:
        """``[]``, since a control holds no link."""
        self._check()
        return []
