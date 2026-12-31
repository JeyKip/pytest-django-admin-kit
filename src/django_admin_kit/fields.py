"""The fields of an admin form, as the page shows them.

A field is addressed by its name, never by the label shown next to it. Its element is
the box the admin draws around label, control and help text, which is the one thing
every field has whether the user may fill it or only read it.
"""

from __future__ import annotations

from collections.abc import Mapping
from enum import Enum
from typing import TYPE_CHECKING, Any, Callable, Dict
from urllib.parse import SplitResult, urlsplit

from django.contrib.admin import ModelAdmin
from django.db.models import Model
from django.utils import translation
from playwright.sync_api import Locator

from ._html import css_classes
from .normalize import Normalizers
from .rendered import Link, RenderedValue, text_of

if TYPE_CHECKING:
    from .pages import ChangelistPage, CreatePage, EditPage, FormPage
    from .widgets import Widget, Widgets


_NOTHING = object()
"""What a source has for a field it says nothing about, which `None` cannot stand for."""


class PagePopulationMode(str, Enum):
    """Which of a form's fields ``FormPage.populate`` and ``InlineForm.populate`` fill.

    A member is its own word, so ``PagePopulationMode.REQUIRED`` and ``"required"`` are
    the same thing to pass and the same thing to read in a failure.
    """

    REQUIRED = "required"
    OPTIONAL = "optional"
    ALL = "all"


class FieldChoice:
    """One option a field offers: its ``value``, what the form posts, and its ``label``,
    what the user reads.

    A choice compares equal to another choice and to a ``(value, label)`` pair, as a
    tuple or a list, and to nothing else. A bare string is neither part, so a test
    says which one it means: ``field.value.label == "Tools"``.
    """

    def __init__(self, value: str, label: str) -> None:
        self._value = value
        self._label = label

    @property
    def value(self) -> str:
        return self._value

    @property
    def label(self) -> str:
        return self._label

    def __eq__(self, other: object) -> bool:
        if isinstance(other, FieldChoice):
            return (self._value, self._label) == (other._value, other._label)
        if isinstance(other, (tuple, list)) and len(other) == 2:
            return (self._value, self._label) == tuple(other)
        return NotImplemented

    def __hash__(self) -> int:
        return hash((self._value, self._label))

    def __repr__(self) -> str:
        return f"FieldChoice({self._value!r}, {self._label!r})"


class FormFile:
    """The file a file field holds: its ``name``, and its ``href`` when the server stores it.

    A stored file has the name the admin shows after "Currently" and the link it draws to
    the file there, as a ``SplitResult``, the way ``Link.href`` is. A file the user chose
    but has not uploaded yet has the name the browser gives it, without its folders, and
    ``href`` ``None``.

    A file compares equal to another file and to a ``(name, href)`` pair, as a tuple or
    a list, with ``href`` given as a string, already split, or ``None``. A bare string is
    only one part, so a test that cares about the name says so:
    ``field.value.name == "manuals/a.pdf"``.
    """

    def __init__(self, name: str, href: str | SplitResult | None) -> None:
        self._name = name
        self._href = urlsplit(href) if isinstance(href, str) else href

    @property
    def name(self) -> str:
        return self._name

    @property
    def href(self) -> SplitResult | None:
        return self._href

    def __eq__(self, other: object) -> bool:
        if isinstance(other, FormFile):
            return (self._name, self._href) == (other._name, other._href)
        if isinstance(other, (tuple, list)) and len(other) == 2:
            name, href = other
            if isinstance(name, str) and (href is None or isinstance(href, (str, SplitResult))):
                return self == FormFile(name, href)
        return NotImplemented

    def __hash__(self) -> int:
        return hash((self._name, self._href))

    def __repr__(self) -> str:
        href = None if self._href is None else self._href.geturl()
        return f"FormFile({self._name!r}, {href!r})"


class ControlField:
    """A field the admin draws with a control, or with a value to read in its place: the
    base class of every field the package reads and fills.

    ``language`` is the one the page was rendered in, which decides what the admin put
    after the label. ``check`` is run before every read, and fails when the browser no
    longer shows the page the field is on. ``normalizers`` read the value of a field the
    user may only read, by what stands behind it on the page ``model_admin`` draws, and
    ``widgets`` read and fill the field's control. ``fieldset`` is the one the field is
    drawn in, opened before the field is filled when it is collapsed. ``page`` is the form
    page the field is on, which opens the popups of its related objects. ``html_name`` is the
    name the field's control posts, when it is not ``name``.
    """

    def __init__(
        self,
        element: Locator,
        name: str,
        *,
        language: str,
        check: Callable[[], None],
        normalizers: Normalizers,
        model_admin: ModelAdmin,
        widgets: Widgets,
        fieldset: Fieldset | None = None,
        page: FormPage | None = None,
        html_name: str | None = None,
    ) -> None:
        self._element = element
        self._name = name
        self._html_name = name if html_name is None else html_name
        self._language = language
        self._check = check
        self._normalizers = normalizers
        self._model_admin = model_admin
        self._widgets = widgets
        self._fieldset = fieldset
        self._page = page

    @property
    def name(self) -> str:
        """The name the form knows the field by."""
        return self._name

    @property
    def html_name(self) -> str:
        """The name the field's control posts with the form. It is the same as ``name``,
        except in an inline form, where the admin puts the form's prefix in front of it,
        such as ``"lines-0-quantity"``. A widget class finds the control by it."""
        return self._html_name

    @property
    def native(self) -> Locator:
        """The field's box, unwrapped, for anything the package does not model."""
        return self._element

    @property
    def label(self) -> str:
        """The label the admin shows next to the field, as data and never as an address.

        The suffix the form puts after every label, ``:`` in English and whatever the
        page's language makes of it, is not part of the label and is taken off.
        """
        self._check()
        label = text_of(self._label)
        # The suffix is Django's own translated ":", so the catalog says what the page
        # ends each label with: "Name:" in English, "Name\xa0:" in French, a full-width
        # colon in Traditional Chinese. It is looked up in the page's language, not the
        # test's: a project that picks the language per request renders the page in
        # one while the test thread is in another. Collapsing the suffix as the label
        # was collapsed turns the French "\xa0:" into ":", so "Name :" ends with it
        # and the space left over is dropped too.
        with translation.override(self._language):
            suffix = " ".join(translation.gettext(":").split())
        return label[: -len(suffix)].rstrip() if label.endswith(suffix) else label

    @property
    def editable(self) -> bool:
        """Whether the field has a control to fill, rather than a value to read."""
        self._check()
        return self._element.locator("div.readonly").count() == 0

    @property
    def value(self) -> Any:
        """What the field holds right now, as the user reads it.

        A control is read by its widget class: a checkbox reads as ``True`` or
        ``False``, a select as the ``FieldChoice`` chosen, a file input as the
        ``FormFile`` it holds or ``None``, anything else as the text typed into it. A
        field the user may only read is read as a changelist cell is: its text, or the
        boolean the admin drew as an icon. A control no widget class
        recognizes raises ``LookupError``.
        """
        self._check()
        if not self.editable:
            return self._rendered.value
        return self._widget("read").read(self)

    @property
    def links(self) -> list[Link]:
        """The links in a rendered-only field's value, in order, like ``Cell.links``.

        ``[]`` for an editable field: its value is what the control holds, and the
        icons the admin may draw next to a select are not part of it.
        """
        self._check()
        return [] if self.editable else self._rendered.links

    @property
    def errors(self) -> list[str]:
        """The errors the admin shows for the field, in order; ``[]`` when it shows none.

        A field can fail several rules at once, so this is always a list.
        """
        self._check()
        return [text_of(item) for item in self._own("ul.errorlist > li")]

    def fill(self, value: Any) -> None:
        """Put ``value`` into the field, the way a user would.

        The field's widget class fills it: a checkbox is checked or cleared by the
        value's truth, a select is given the option that stands for the value, a file
        input is given the file at a path, and every other control is filled with the
        value's text, ``None`` emptying it. A field the
        user may only read has nothing to fill, and a control no widget class recognizes
        cannot be filled: both raise ``LookupError``. A field in a collapsed fieldset is
        filled once the fieldset is opened, as the user has to open it first.
        """
        self._check()
        if not self.editable:
            raise LookupError(
                f"The field {self._name!r} is rendered only, so there is nothing to fill."
            )
        widget = self._widget("fill")
        self._reveal_fields()
        widget.fill(self, value)

    @property
    def choices(self) -> list[FieldChoice]:
        """The options a select offers, in order, the blank one included.

        ``[]`` for any other field: a text input has no fixed set of options, and a
        field the user may only read offers none.
        """
        self._check()
        if not self.editable:
            return []
        choices = getattr(self._widgets.widget_for(self), "choices", None)
        return [] if choices is None else choices(self)

    def add_related(self) -> CreatePage:
        """Click the "+" the admin draws next to the field, and return the page it opens in
        a popup, which adds a related object.

        It is filled and saved as any create page. Once the admin accepts it, the popup
        closes and the field holds the new object. Radio buttons are the exception, since the
        admin's script does not add the new object to them. A field without a "+", such as one
        whose related objects the user may not add, raises ``LookupError``.
        """
        # Imported here, since the pages module imports this one.
        from .pages import CreatePage

        self._check()
        link = self._element.locator("a.add-related")
        if self._page is None or not link.count():
            raise LookupError(f"The field {self._name!r} offers no way to add a related object.")
        self._reveal_fields()
        return self._page._open_popup(link, CreatePage)

    def change_related(self) -> EditPage:
        """Click the pencil the admin draws next to the field, and return the page it opens
        in a popup, which changes the related object chosen.

        It is filled and saved as any edit page. Once the admin accepts it, the popup closes
        and the field shows the object's new label. A field without a pencil, and one with
        nothing chosen, raise ``LookupError``.
        """
        from .pages import EditPage

        self._check()
        link = self._element.locator("a.change-related")
        if self._page is None or not link.count():
            raise LookupError(f"The field {self._name!r} offers no way to change a related object.")
        # The admin's script gives the pencil a link only while an object is chosen.
        if link.get_attribute("href") is None:
            raise LookupError(f"The field {self._name!r} has no related object chosen to change.")
        self._reveal_fields()
        return self._page._open_popup(link, EditPage)

    def choose_related(self) -> ChangelistPage:
        """Click the magnifying glass the admin draws next to a raw-ID input, and return the
        changelist it opens in a popup, to choose a related object from.

        It is read, searched and filtered as any changelist. ``choose()`` on one of its rows
        closes the popup and puts the row's object in the field. A field without a magnifying
        glass raises ``LookupError``.
        """
        from .pages import ChangelistPage

        self._check()
        link = self._element.locator("a.related-lookup")
        if self._page is None or not link.count():
            raise LookupError(
                f"The field {self._name!r} offers no way to look up a related object."
            )
        self._reveal_fields()
        return self._page._open_popup(link, ChangelistPage)

    def _reveal_fields(self) -> None:
        """Make the field visible, as the browser neither fills nor clicks what the user
        cannot see."""
        if self._fieldset is not None:
            self._fieldset._reveal_fields()

    def _widget(self, verb: str) -> Widget:
        """The widget class that reads and fills the field. A field none of them
        recognizes is reported at once, where waiting for a control would time out."""
        widget = self._widgets.widget_for(self)
        if widget is None:
            raise LookupError(
                f"No widget class can {verb} the field {self._name!r}. Add one for it to "
                "DJANGO_ADMIN_KIT['widgets']."
            )
        return widget

    def _own(self, selector: str) -> list[Locator]:
        """The elements matching ``selector`` that belong to this field, in page order.

        A field that shares its line with others has a box of its own. Django 4.2 to 6.0
        put its errors and its help next to that box, in a wrapper around them; the
        others put them inside it. The wrapper holds one field, so what is in it is this
        field's.
        """
        found = self._element.locator(selector).all()
        if "fieldBox" in css_classes(self._element):
            wrapper = self._element.locator("xpath=..")
            found = wrapper.locator(f":scope > {selector}").all() + found
        return found

    @property
    def _label(self) -> Locator:
        # Django labels most fields with `label` and, from 6.0, a widget that groups
        # several inputs with `legend`.
        return self._element.locator("label, legend").first

    @property
    def _rendered(self) -> RenderedValue:
        return RenderedValue(
            self._rendered_element,
            self._name,
            check=self._check,
            normalizers=self._normalizers,
            model_admin=self._model_admin,
        )

    @property
    def _rendered_element(self) -> Locator:
        return self._element.locator("div.readonly")

    def __repr__(self) -> str:
        return f"ControlField({self._name!r})"


class FormField(ControlField):
    """One field of an admin form: a ``ControlField`` that also says whether the form
    requires it and what help the admin shows with it. It takes the arguments
    ``ControlField`` does."""

    @property
    def required(self) -> bool:
        """Whether the form requires a value, as the admin tells the user.

        The admin marks a required field on its label, from the form field as the form
        finally has it, so a ``ModelForm`` that changes what the model says is read the
        way the user sees it. A field the user may only read is never required.
        """
        self._check()
        return "required" in css_classes(self._label)

    @property
    def help_text(self) -> str:
        """The help the admin shows with the field, or ``""`` when it shows none.

        It is read as the user reads it, without its markup. A field the user may only
        read has the help of the model field behind it.
        """
        self._check()
        # The admin's date-time script puts its time zone note in the same class, but
        # the note is about the browser, not the field.
        helps = self._own("div.help:not(.timezonewarning)")
        return text_of(helps[0]) if helps else ""

    def __repr__(self) -> str:
        return f"FormField({self._name!r})"


class Fields(Dict[str, FormField]):
    """The fields of a form or of one of its fieldsets, by name, in the order the admin
    presents them.

    A plain dict, so membership, ``set()`` and ``list()`` are what they always are;
    only a miss says more than a bare ``KeyError`` would.
    """

    def __missing__(self, key: str) -> FormField:
        raise KeyError(
            f"No field named {key!r} here. Fields: {', '.join(repr(name) for name in self)}."
        )


class Fieldset:
    """One fieldset of an admin form: the box the admin draws a few of its fields in,
    under a name of its own or none.

    The fieldset is the one at its position on the page, read each time it is used.
    ``check`` is run before every read. ``prefix`` is the one the admin puts in front of the
    names its fields' controls post, as in an inline form, or ``None``. The other arguments
    are what each of its fields is built with, as ``FormField`` describes them.
    """

    def __init__(
        self,
        element: Locator,
        *,
        language: str,
        check: Callable[[], None],
        normalizers: Normalizers,
        model_admin: ModelAdmin,
        widgets: Widgets,
        page: FormPage | None = None,
        prefix: str | None = None,
    ) -> None:
        self._element = element
        self._language = language
        self._check = check
        self._normalizers = normalizers
        self._model_admin = model_admin
        self._widgets = widgets
        self._page = page
        self._prefix = prefix

    @property
    def native(self) -> Locator:
        """The ``fieldset`` element, unwrapped, for anything the package does not model."""
        return self._element

    @property
    def name(self) -> str | None:
        """The name the admin shows over the fieldset, as the user reads it, without its
        markup, or ``None`` for a fieldset without one, as Django has it."""
        self._check()
        heading = self._element.locator(":scope > h2, :scope > details > summary > h2")
        if heading.count() == 0:
            return None
        # Before Django 5.1 the admin's script appends " (", a "Show" link and ")" to
        # the name of a fieldset that collapses, so those three are left out.
        text = heading.first.evaluate(
            """h => {
                const toggle = h.querySelector(":scope > a.collapse-toggle");
                const added = toggle ? [toggle.previousSibling, toggle, toggle.nextSibling] : [];
                return Array.from(h.childNodes)
                    .filter(node => !added.includes(node))
                    .map(node => node.textContent)
                    .join("");
            }"""
        )
        return " ".join(text.split())

    @property
    def description(self) -> str | None:
        """The description the admin shows under the name, as the user reads it, without
        its markup, or ``None`` for a fieldset without one, as Django has it."""
        self._check()
        descriptions = self._element.locator(
            ":scope > div.description, :scope > details > div.description"
        ).all()
        return text_of(descriptions[0]) if descriptions else None

    @property
    def fields(self) -> Fields:
        """The fieldset's fields, by name, in the order the admin presents them.

        A field the admin renders hidden is not shown to the user, so it is not here
        either, as in ``page.fields``.
        """
        self._check()
        # Each line of a fieldset is a `form-row` carrying a `field-<name>` class per
        # field on it: a line with one field is that field's box, a line with several
        # holds a `fieldBox` per field.
        fields = Fields()
        for row in self._element.locator(".form-row").all():
            boxes = [row] if len(_field_names(row)) == 1 else row.locator(".fieldBox").all()
            for box in boxes:
                if "hidden" in css_classes(box):
                    continue
                for name in _field_names(box):
                    fields[name] = FormField(
                        box,
                        name,
                        language=self._language,
                        check=self._check,
                        normalizers=self._normalizers,
                        model_admin=self._model_admin,
                        widgets=self._widgets,
                        fieldset=self,
                        page=self._page,
                        html_name=None if self._prefix is None else f"{self._prefix}-{name}",
                    )
        return fields

    @property
    def collapsible(self) -> bool:
        """Whether the page offers the user a toggle to collapse and open the fieldset.

        It follows what the page renders: the admin draws a fieldset that shows errors
        open and without its toggle, so that one is not collapsible.
        """
        self._check()
        return self._toggle.count() > 0

    @property
    def collapsed(self) -> bool:
        """Whether the fieldset's fields are hidden under its name right now."""
        self._check()
        # Before Django 5.1 the admin's script marks a collapsed fieldset with a class;
        # later versions draw a collapsible one as a `details` that is not open.
        return bool(
            self._element.evaluate(
                "f => f.classList.contains('collapsed')"
                " || f.querySelector(':scope > details:not([open])') !== null"
            )
        )

    def open(self) -> None:
        """Open the fieldset through its toggle, as the user does. Nothing happens when
        it is open already; a fieldset that is not collapsible raises ``LookupError``."""
        self._set_collapsed(False, "opened")

    def close(self) -> None:
        """Collapse the fieldset through its toggle, as the user does. Nothing happens
        when it is collapsed already; a fieldset that is not collapsible raises
        ``LookupError``."""
        self._set_collapsed(True, "closed")

    def _reveal_fields(self) -> None:
        """Open the fieldset when it is collapsed, as the user has to before using its fields."""
        if self.collapsed:
            self.open()

    def _set_collapsed(self, collapsed: bool, done: str) -> None:
        if not self.collapsible:
            name = self.name
            fieldset = "A fieldset without a name" if name is None else f"The fieldset {name!r}"
            raise LookupError(f"{fieldset} cannot be {done}: the page offers no toggle for it.")
        if self.collapsed != collapsed:
            self._toggle.click()

    @property
    def _toggle(self) -> Locator:
        # The "Show" and "Hide" link the admin's script adds before Django 5.1, or the
        # summary of the `details` later versions draw.
        return self._element.locator(":scope > h2 > a.collapse-toggle, :scope > details > summary")


class _TabularField(FormField):
    """A field of a form in a tabular inline, whose box is a cell of the inline's table.

    The admin draws the field's label and help once for the whole column, in ``header``, the
    heading over the cell. The other arguments are the ones ``FormField`` takes.
    """

    def __init__(self, element: Locator, name: str, *, header: Locator, **arguments: Any) -> None:
        super().__init__(element, name, **arguments)
        self._header = header

    @property
    def help_text(self) -> str:
        """The help the admin shows when the user points at the icon next to the column's
        label, or ``""`` when there is none."""
        self._check()
        icon = self._header.locator("img.help-tooltip")
        if icon.count() == 0:
            return ""
        title = icon.get_attribute("title") or ""
        return " ".join(title.split())

    @property
    def editable(self) -> bool:
        """Whether the field has a control to fill, rather than a value to read."""
        self._check()
        # The admin draws a value to read in a plain <p>, but a control can be in a <p> too,
        # such as the input of a stored file. So the cell is searched for a control that posts
        # under the field's name. Some controls add to that name, such as "_0" for the date of
        # a date and time.
        return self._element.locator(f'[name^="{self._html_name}"]').count() > 0

    @property
    def _label(self) -> Locator:
        # The heading holds the label's text, and the admin marks a required field on it.
        return self._header

    @property
    def _rendered_element(self) -> Locator:
        # A cell with a value to read holds nothing else. The browser moves some markup, such
        # as a list, out of the <p> the admin puts it in, so the whole cell is read.
        return self._element


class _FieldCategoriesMixin:
    """Adds the names of a form's fields by category: required, optional, read-only and
    editable. The page's own form and the forms of its inlines share it."""

    @property
    def fields(self) -> Fields:
        raise NotImplementedError

    @property
    def required_fields(self) -> set[str]:
        """The names of the fields the form requires."""
        return {name for name, field in self.fields.items() if field.required}

    @property
    def optional_fields(self) -> set[str]:
        """The names of the fields the user may fill or leave alone.

        A field the user may only read is in neither set: there is nothing to fill.
        """
        return {
            name for name, field in self.fields.items() if field.editable and not field.required
        }

    @property
    def readonly_fields(self) -> set[str]:
        """The names of the fields the user may only read.

        They follow what the admin renders rather than the admin's own ``readonly_fields``,
        so for a user who may only view, every field is here.
        """
        return {name for name, field in self.fields.items() if not field.editable}

    @property
    def editable_fields(self) -> set[str]:
        """The names of the fields with a control to fill: the required and the optional
        ones together."""
        return {name for name, field in self.fields.items() if field.editable}


def _populate(fields: Mapping[str, ControlField], source: Any, values: dict[str, Any]) -> None:
    """Fill ``fields`` from ``source`` and ``values``, as ``FormPage.populate`` describes it,
    passing over a field the user may only read.

    Every form fills its fields this way: a page's and an inline form's the ones in the mode
    asked for, and a changelist row's all of them.
    """
    for name, field in fields.items():
        if not field.editable:
            continue
        value = values[name] if name in values else _value_of(source, name)
        if value is not _NOTHING:
            field.fill(value)


def _fields_in_mode(fields: Fields, mode: PagePopulationMode) -> Fields:
    """The ``fields`` that populating a form in ``mode`` fills, in the same order."""
    wanted = PagePopulationMode(mode)
    return Fields((name, field) for name, field in fields.items() if _in_mode(field, wanted))


def _in_mode(field: FormField, mode: PagePopulationMode) -> bool:
    """Whether populating a form in ``mode`` fills ``field``, when the user may fill it."""
    if mode is PagePopulationMode.REQUIRED:
        return field.required
    if mode is PagePopulationMode.OPTIONAL:
        return not field.required
    return True


def _value_of(source: Any, name: str) -> Any:
    """What ``source`` holds for the field named ``name``, or ``_NOTHING``.

    A dictionary is read by key and anything else by attribute, so a model instance, a
    namespace and a project's own object are all sources, and only the form's own field
    names are ever asked for.
    """
    if source is None:
        return _NOTHING
    if isinstance(source, Mapping):
        return source.get(name, _NOTHING)
    # A many-to-many field holds the related objects, which an unsaved instance has none
    # of yet: Django refuses to look them up until it has a primary key.
    if isinstance(source, Model) and name in {f.name for f in source._meta.many_to_many}:
        return _NOTHING if source.pk is None else list(getattr(source, name).all())
    return getattr(source, name, _NOTHING)


def _field_names(element: Locator) -> list[str]:
    # A field's box carries one `field-<name>` class; a line with several fields
    # carries all of theirs. For example, class="form-row field-sku field-price".
    classes = css_classes(element)
    return [c[len("field-") :] for c in classes if c.startswith("field-")]
