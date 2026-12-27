"""The widget classes that read and fill a form's controls.

A widget class recognizes its widget by a marker, a CSS selector found inside a field's
box, and says how to read the field and how to fill it. The marker only picks the
class: ``read`` and ``fill`` get the whole field and find their own elements in its box.
"""

from __future__ import annotations

import datetime
import mimetypes
import os
from typing import TYPE_CHECKING, Any, Iterable, Protocol

from django.core.files import File
from django.db.models import Model
from django.db.models.fields.files import FieldFile
from django.utils import timezone
from playwright.sync_api import FilePayload, Locator

from .fields import FieldChoice, FormFile
from .rendered import text_of

if TYPE_CHECKING:
    from .fields import ControlField

# The multiple select the admin draws for `filter_horizontal` and `filter_vertical`: classed
# `selectfilter` or `selectfilterstacked` as rendered, and `filtered` once its script has
# turned it into two lists. The list that then carries the field's name holds the chosen
# options without selecting them, so a multiple select would read it as nothing chosen.
# `FilteredSelectMultipleWidget` takes it, and the multiple select never does.
_FILTER_WIDGET = ".filtered, .selectfilter, .selectfilterstacked"

# Every option the admin's autocomplete view offers a box for an empty search, as
# `[value, label]` pairs, page by page. Asked from inside the page, so it carries the session.
_AUTOCOMPLETE_OPTIONS = """async select => {
    const options = [];
    for (let page = 1; ; page++) {
        const query = new URLSearchParams({
            term: "",
            app_label: select.dataset.appLabel,
            model_name: select.dataset.modelName,
            field_name: select.dataset.fieldName,
            page,
        });
        const response = await fetch(`${select.getAttribute("data-ajax--url")}?${query}`);
        if (!response.ok) {
            throw new Error(`The admin's autocomplete view answered ${response.status}.`);
        }
        const answer = await response.json();
        options.push(...answer.results.map(result => [result.id, result.text]));
        if (!answer.pagination.more) {
            return options;
        }
    }
}"""

# Leaves exactly the `[value, label]` pairs given chosen in an autocomplete box, in that order,
# as select2 documents it: an option per value, then `change`. The blank option Django draws
# in an optional box stays, so the box can be emptied again.
_CHOOSE_AUTOCOMPLETE_OPTIONS = """(select, chosen) => {
    const blank = [...select.options].filter(option => option.value === "");
    select.replaceChildren(...blank);
    blank.forEach(option => (option.selected = false));
    for (const [value, label] of chosen) {
        if (value === "") {
            blank[0].selected = true;
        } else {
            select.append(new Option(label, value, true, true));
        }
    }
    django.jQuery(select).trigger("change");
}"""


class Widget(Protocol):
    """What the package asks of a widget class. ``choices(field)`` is optional."""

    def marker(self, field: ControlField) -> str: ...

    def read(self, field: ControlField) -> Any: ...

    def fill(self, field: ControlField, value: Any) -> None: ...


class CheckboxWidget:
    """A checkbox, read and filled as a boolean."""

    def marker(self, field: ControlField) -> str:
        return f'input[type="checkbox"][name="{field.html_name}"]'

    def read(self, field: ControlField) -> bool:
        return self._control(field).is_checked()

    def fill(self, field: ControlField, value: Any) -> None:
        self._control(field).set_checked(bool(value))

    def _control(self, field: ControlField) -> Locator:
        return field.native.locator(f'input[type="checkbox"][name="{field.html_name}"]')


class AutocompleteWidget:
    """The box the admin draws for a field named in ``autocomplete_fields``, read and filled
    as a select is: as the ``FieldChoice`` chosen, or as the list of them for a many-to-many
    field.

    The box holds only the options chosen. The others come from the admin's autocomplete
    view as the user types, so ``choices`` asks that view for every option it offers, and
    ``fill`` puts the options wanted in the box the way select2, the script behind it,
    documents.
    """

    def marker(self, field: ControlField) -> str:
        return f'select.admin-autocomplete[name="{field.html_name}"]'

    def read(self, field: ControlField) -> FieldChoice | list[FieldChoice] | None:
        chosen = [
            _choice(option) for option in self._control(field).locator("option:checked").all()
        ]
        if self._multiple(field):
            return chosen
        # Django draws no option at all in a required box with nothing chosen, so it reads as
        # radio buttons with none checked do.
        return chosen[0] if chosen else None

    def fill(self, field: ControlField, value: Any) -> None:
        """Chooses the option for ``value``, written as for a select, or for a many-to-many
        field exactly the options for a list of values, in the order given. ``None`` empties
        the box: it picks the blank option of an optional one, and clears a many-to-many one.
        """
        choices = self.choices(field)
        if self._multiple(field):
            # A value given twice is chosen once, as a multiple select chooses it.
            wanted = list(
                dict.fromkeys(_option_for(field, choices, item) for item in _values(field, value))
            )
        else:
            wanted = [_option_for(field, choices, value)]
        self._control(field).evaluate(
            _CHOOSE_AUTOCOMPLETE_OPTIONS, [[option.value, option.label] for option in wanted]
        )

    def choices(self, field: ControlField) -> list[FieldChoice]:
        """Every option the admin's autocomplete view offers for an empty search, in its
        order, after the blank option Django draws in an optional box."""
        control = self._control(field)
        blank = [_choice(option) for option in control.locator('option[value=""]').all()]
        offered = control.evaluate(_AUTOCOMPLETE_OPTIONS)
        return [*blank, *(FieldChoice(value, label) for value, label in offered)]

    def _multiple(self, field: ControlField) -> bool:
        return bool(self._control(field).evaluate("select => select.multiple"))

    def _control(self, field: ControlField) -> Locator:
        return field.native.locator(f'select.admin-autocomplete[name="{field.html_name}"]')


class SelectWidget:
    """A select, read as the ``FieldChoice`` chosen and filled with the option that
    stands for a value."""

    def marker(self, field: ControlField) -> str:
        return f'select[name="{field.html_name}"]:not([multiple])'

    def read(self, field: ControlField) -> FieldChoice:
        option = self._control(field).locator("option:checked")
        return FieldChoice(option.get_attribute("value") or "", text_of(option))

    def fill(self, field: ControlField, value: Any) -> None:
        option = _option_for(field, self.choices(field), value)
        # An option is asked for by its value, except the blank one, whose value is the
        # empty string: the browser layer reads that as "select nothing" on the versions
        # that still run on Python 3.8, so it is asked for by its label.
        if option.value:
            self._control(field).select_option(value=option.value)
        else:
            self._control(field).select_option(label=option.label)

    def choices(self, field: ControlField) -> list[FieldChoice]:
        """The options the select offers, in order, the blank one included."""
        return [
            FieldChoice(option.get_attribute("value") or "", text_of(option))
            for option in self._control(field).locator("option").all()
        ]

    def _control(self, field: ControlField) -> Locator:
        return field.native.locator(f'select[name="{field.html_name}"]')


class SelectMultipleWidget:
    """A select with ``multiple``, read as the list of ``FieldChoice``s chosen and filled
    with the options for a list of values, each spelled as for a select."""

    def marker(self, field: ControlField) -> str:
        return f'select[multiple][name="{field.html_name}"]:not({_FILTER_WIDGET})'

    def read(self, field: ControlField) -> list[FieldChoice]:
        return [_choice(option) for option in self._options(field, ":checked")]

    def fill(self, field: ControlField, value: Any) -> None:
        """Chooses exactly the options for ``value``, a list or another iterable of values,
        and clears the choice for ``None``."""
        choices = self.choices(field)
        options = [_option_for(field, choices, item) for item in _values(field, value)]
        self._control(field).select_option(value=[option.value for option in options])

    def choices(self, field: ControlField) -> list[FieldChoice]:
        """The options the select offers, in order."""
        return [_choice(option) for option in self._options(field)]

    def _options(self, field: ControlField, state: str = "") -> list[Locator]:
        return self._control(field).locator(f"option{state}").all()

    def _control(self, field: ControlField) -> Locator:
        return field.native.locator(f'select[multiple][name="{field.html_name}"]')


class FilteredSelectMultipleWidget:
    """The two lists the admin's script draws for ``filter_horizontal`` and
    ``filter_vertical``, read as the ``FieldChoice``s in the chosen list, as shown, and filled
    by moving options between the lists, as a user does.

    The script keeps the original select as the list of available options, renamed with
    ``_old``, and draws the chosen list under the field's name. It selects the chosen options
    only when the form is sent, so they are read from the list they are in. Neither list is
    sorted: a moved option goes to the end of the other one, so the order the lists started
    in is kept nowhere on the page.
    """

    def marker(self, field: ControlField) -> str:
        # `filtered` once the script has drawn the lists; the other two as rendered.
        return ", ".join(
            f'select.{kind}[name="{field.html_name}"]'
            for kind in ("filtered", "selectfilter", "selectfilterstacked")
        )

    def read(self, field: ControlField) -> list[FieldChoice]:
        return [_choice(option) for option in self._chosen(field).all()]

    def fill(self, field: ControlField, value: Any) -> None:
        """Chooses exactly the options for ``value``, a list or another iterable of values,
        in the order given, and clears the choice for ``None``.

        Every chosen option is removed at once, then each one wanted is moved in, so the chosen
        list reads them in the order given. Nothing moves when the chosen list already holds
        them in that order, or when a value has no option.
        """
        choices = self.choices(field)
        # A value given twice is chosen once, as a multiple select chooses it. A dict drops the
        # repeats and keeps the order given, which a set would lose.
        wanted = list(
            dict.fromkeys(_option_for(field, choices, item) for item in _values(field, value))
        )
        if self.read(field) == wanted:
            return
        if self._chosen(field).count():
            # The control is disabled, or does nothing, while the chosen list is empty.
            selector = field.native.locator(f'select.filtered[name="{field.html_name}"]').locator(
                "xpath=ancestor::div[contains(concat(' ', @class, ' '), ' selector ')][1]"
            )
            selector.locator(".selector-clearall").click()
        for option in wanted:
            _move(self._available(field, f"[value={_css_string(option.value)}]"))

    def choices(self, field: ControlField) -> list[FieldChoice]:
        """The options of both lists: the available ones, then the chosen ones, as shown."""
        return [
            _choice(option)
            for options in (self._available(field), self._chosen(field))
            for option in options.all()
        ]

    def _available(self, field: ControlField, which: str = "") -> Locator:
        return field.native.locator(f'select.filtered[name="{field.html_name}_old"] option{which}')

    def _chosen(self, field: ControlField) -> Locator:
        return field.native.locator(f'select.filtered[name="{field.html_name}"] option')


class RadioWidget:
    """Radio buttons, read as the ``FieldChoice`` checked and filled by checking the
    option that stands for a value, spelled as for a select."""

    def marker(self, field: ControlField) -> str:
        return f'input[type="radio"][name="{field.html_name}"]'

    def read(self, field: ControlField) -> FieldChoice | None:
        # The browser checks none until a value is given, unlike a select.
        checked = field.native.locator(f'input[type="radio"][name="{field.html_name}"]:checked')
        return self._choice(checked) if checked.count() else None

    def fill(self, field: ControlField, value: Any) -> None:
        option = _option_for(field, self.choices(field), value)
        for radio in self._inputs(field).all():
            if (radio.get_attribute("value") or "") == option.value:
                radio.check()
                return

    def choices(self, field: ControlField) -> list[FieldChoice]:
        """The options the radio buttons offer, in order, the blank one included."""
        return [self._choice(radio) for radio in self._inputs(field).all()]

    def _choice(self, radio: Locator) -> FieldChoice:
        # Each input sits inside the label that names its option.
        label = radio.locator("xpath=ancestor::label[1]")
        return FieldChoice(radio.get_attribute("value") or "", text_of(label))

    def _inputs(self, field: ControlField) -> Locator:
        return field.native.locator(f'input[type="radio"][name="{field.html_name}"]')


class SplitDateTimeWidget:
    """The admin's date and time inputs of one date-time, read as the pair of texts they
    hold and filled from a ``datetime``, a ``(date, time)`` pair or ``None``."""

    def marker(self, field: ControlField) -> str:
        # The admin draws the two inputs in a `p.datetime`, which a project's own widget
        # of two inputs doesn't.
        return f'p.datetime input[name="{field.html_name}_0"]'

    def read(self, field: ControlField) -> tuple[str, str]:
        return self._input(field, 0).input_value(), self._input(field, 1).input_value()

    def fill(self, field: ControlField, value: Any) -> None:
        date, time = self._texts(field, value)
        self._input(field, 0).fill(date)
        self._input(field, 1).fill(time)

    def _texts(self, field: ControlField, value: Any) -> tuple[str, str]:
        """The date and the time to type for ``value``. Dates and times are typed in ISO
        format, which the admin accepts in any locale."""
        if value is None:
            return "", ""
        if isinstance(value, datetime.datetime):
            # The admin reads what is typed in the current time zone.
            if timezone.is_aware(value):
                value = timezone.localtime(value)
            return value.date().isoformat(), value.time().isoformat()
        if isinstance(value, (tuple, list)) and len(value) == 2:
            date, time = value
            # A datetime is also a date, but not one the date input takes.
            date_fits = _can_fill(date, datetime.date) and not isinstance(date, datetime.datetime)
            if date_fits and _can_fill(time, datetime.time):
                return _part_text(date), _part_text(time)
        raise TypeError(
            f"The field {field.name!r} takes a datetime, a (date, time) pair or None, "
            f"not {value!r}. Each half of the pair is a date or time, text, or None."
        )

    def _input(self, field: ControlField, index: int) -> Locator:
        return field.native.locator(f'input[name="{field.html_name}_{index}"]')


class FileWidget:
    """A file input, read as the ``FormFile`` it holds or ``None``, filled with the file at a
    path or with a Django ``File``, and emptied with ``None`` or ``""``.

    It takes the admin's file input with and without the "Currently" and "Clear" parts it
    draws for a stored file, and a plain file input of a project's own.
    """

    def marker(self, field: ControlField) -> str:
        return f'input[type="file"][name="{field.html_name}"]'

    def read(self, field: ControlField) -> FormFile | None:
        """What a submission would send: ``None`` while "Clear" is checked, or else the
        file chosen in the input, or else the stored one the admin shows, or else ``None``.
        """
        clear = self._clear(field)
        if clear.count() and clear.is_checked():
            return None
        # The browser gives a chosen file's name without its folders, and nothing else of
        # where it came from.
        chosen = self._input(field).evaluate(
            "input => input.files.length ? input.files[0].name : null"
        )
        if chosen is not None:
            return FormFile(chosen, None)
        stored = self._stored(field)
        if stored.count():
            return FormFile(text_of(stored), stored.get_attribute("href") or "")
        return None

    def fill(self, field: ControlField, value: Any) -> None:
        """Chooses the file at ``value``, a path as text or a path object, or uploads the
        content of a Django ``File``, such as the ``FieldFile`` a model instance holds, under
        its name without folders. ``None``, ``""`` and a ``FieldFile`` with no file empty the
        field: they drop the chosen file and check "Clear" when the field holds a stored
        one."""
        if value is None or value == "" or (isinstance(value, FieldFile) and not value):
            self._empty(field)
            return
        if isinstance(value, File):
            self._choose(field, self._payload(field, value))
            return
        if not isinstance(value, (str, os.PathLike)):
            raise TypeError(
                f"The field {field.name!r} takes a path to a file, a Django File, or None or "
                f"'' to empty it, not {value!r}."
            )
        path = os.fsdecode(value)
        # Checked here, so the error names the field rather than coming from the browser.
        if not os.path.isfile(path):
            raise FileNotFoundError(
                f"The field {field.name!r} takes the file at a path, and {path!r} is no file."
            )
        self._choose(field, path)

    def _choose(self, field: ControlField, file: str | FilePayload) -> None:
        # Django rejects a form that uploads a file and clears the stored one at once.
        clear = self._clear(field)
        if clear.count():
            clear.uncheck()
        self._input(field).set_input_files(file)

    def _payload(self, field: ControlField, file: File) -> FilePayload:
        """The content of ``file`` to upload, read through the file itself, so a file kept in
        any storage is uploaded, not only one on the local disk."""
        if not file.name:
            raise ValueError(
                f"The field {field.name!r} takes a file with a name to upload it under, and the "
                f"{type(file).__name__} given has none."
            )
        name = os.path.basename(file.name)
        # A file the caller has open stays open; one opened here is closed again.
        closed = file.closed
        file.open("rb")
        try:
            content = file.read()
        finally:
            if closed:
                file.close()
        mime_type = mimetypes.guess_type(name)[0] or "application/octet-stream"
        return {"name": name, "mimeType": mime_type, "buffer": content}

    def _empty(self, field: ControlField) -> None:
        clear = self._clear(field)
        # The admin draws no "Clear" for a required field, so its stored file stays whatever
        # the user does.
        if not clear.count() and self._stored(field).count():
            raise ValueError(
                f"The field {field.name!r} offers no Clear for the file it holds, so it cannot "
                "be emptied. The admin draws none for a required field."
            )
        self._input(field).set_input_files([])
        if clear.count():
            clear.check()

    def _input(self, field: ControlField) -> Locator:
        return field.native.locator(f'input[type="file"][name="{field.html_name}"]')

    def _stored(self, field: ControlField) -> Locator:
        # The admin names a stored file after "Currently" with a link to it.
        return field.native.locator("p.file-upload > a").first

    def _clear(self, field: ControlField) -> Locator:
        return field.native.locator(f'input[type="checkbox"][name="{field.html_name}-clear"]')


class RawIdWidget:
    """The input the admin draws for a field named in ``raw_id_fields``, read as the text it
    holds, the ids it posts, and filled with ids: text as is, an ``int``, a model instance as
    its pk, or a ``FieldChoice`` as its value. ``None`` empties it. The input for a
    many-to-many field also takes a list of them, joined with ``,`` as the admin joins them.

    The name the admin shows next to the input comes from the server, so it describes the
    stored value until the form is sent again, and it is not part of the value.
    """

    def marker(self, field: ControlField) -> str:
        return ", ".join(
            f'input.{kind}[name="{field.html_name}"]'
            for kind in ("vForeignKeyRawIdAdminField", "vManyToManyRawIdAdminField")
        )

    def read(self, field: ControlField) -> str:
        return self._control(field).input_value()

    def fill(self, field: ControlField, value: Any) -> None:
        if isinstance(value, Iterable) and not isinstance(value, (str, bytes)):
            if not self._many(field):
                raise TypeError(
                    f"The field {field.name!r} takes one id or None, not the list {value!r}."
                )
            text = ",".join(self._id(item) for item in value)
        else:
            text = "" if value is None else self._id(value)
        self._control(field).fill(text)

    def _id(self, value: Any) -> str:
        if isinstance(value, FieldChoice):
            return value.value
        if isinstance(value, Model):
            return str(value.pk)
        return str(value)

    def _many(self, field: ControlField) -> bool:
        return bool(
            self._control(field).evaluate(
                "input => input.classList.contains('vManyToManyRawIdAdminField')"
            )
        )

    def _control(self, field: ControlField) -> Locator:
        return field.native.locator(f'input[name="{field.html_name}"]')


class TextWidget:
    """Whatever one control carries the field's name, read and filled as text."""

    def marker(self, field: ControlField) -> str:
        return f'[name="{field.html_name}"]:not({_FILTER_WIDGET})'

    def read(self, field: ControlField) -> str:
        return self._control(field).input_value()

    def fill(self, field: ControlField, value: Any) -> None:
        self._control(field).fill("" if value is None else str(value))

    def _control(self, field: ControlField) -> Locator:
        return field.native.locator(f'[name="{field.html_name}"]')


class Widgets:
    """The widget classes a form's fields are read and filled through, in the order
    they are tried: the ``custom`` ones, then the built-in ones.

    A built-in class is replaced by putting a custom class in front of it that
    recognizes the same control.
    """

    def __init__(self, custom: Iterable[Widget] = ()) -> None:
        # A text control is any control with the field's name, a checkbox and a select
        # included, so it comes last.
        self._widgets: tuple[Widget, ...] = (
            *custom,
            CheckboxWidget(),
            RadioWidget(),
            # Before the multiple select, which never takes these lists anyway.
            FilteredSelectMultipleWidget(),
            # Before the selects, whose markers match an autocomplete box as well.
            AutocompleteWidget(),
            # Before the select, whose marker matches a multiple select as well.
            SelectMultipleWidget(),
            SelectWidget(),
            SplitDateTimeWidget(),
            # Before the text control, whose marker matches a file input and a raw-ID input as
            # well.
            FileWidget(),
            RawIdWidget(),
            TextWidget(),
        )

    def widget_for(self, field: ControlField) -> Widget | None:
        """The first widget class whose marker matches inside the field's box, or
        ``None`` when none of them recognizes the field.

        Every marker is tried in one browser call, since each call costs a round trip
        whatever it asks.
        """
        index = field.native.evaluate(
            "(box, markers) => markers.findIndex(marker => box.querySelector(marker))",
            [_marker(widget, field) for widget in self._widgets],
        )
        return self._widgets[index] if index >= 0 else None


def _marker(widget: Widget, field: ControlField) -> str:
    """The widget class's marker for the field, checked before the browser sees it."""
    marker = widget.marker(field)
    if not isinstance(marker, str) or not marker:
        raise TypeError(
            f"{type(widget).__name__}.marker() must return a non-empty CSS selector, "
            f"not {marker!r}."
        )
    return marker


def _option_for(field: ControlField, choices: list[FieldChoice], value: Any) -> FieldChoice:
    """The option among ``choices`` that stands for ``value``."""
    offered = {choice.value: choice for choice in choices}
    for spelling in _option_spellings(value):
        if spelling in offered:
            return offered[spelling]
    raise ValueError(
        f"The field {field.name!r} offers no option for {value!r}. Options: "
        f"{', '.join(repr(option) for option in offered) or 'none'}."
    )


def _option_spellings(value: Any) -> list[str]:
    """The option values ``value`` may be written as, in the order they are looked for.

    A select's options are the choice values as ``str()`` renders them, with ``""`` for
    the blank one. The exception is the widget Django gives a nullable boolean, whose
    three options are spelled ``"unknown"``, ``"true"`` and ``"false"``. Both spellings
    are Django's own and the page shows only which options it has, not which widget drew
    them, so a boolean is looked for under either.
    """
    if isinstance(value, FieldChoice):
        return [value.value]
    # A select of related objects offers each one by its primary key, which is what the
    # form posts for it.
    if isinstance(value, Model):
        return [str(value.pk)]
    # `is`, because `1 == True` and a number is no boolean here.
    if value is True:
        return ["True", "true"]
    if value is False:
        return ["False", "false"]
    if value is None:
        return ["", "unknown"]
    return [str(value)]


def _move(option: Locator) -> None:
    """Move an option of the admin's two lists to the other list by double-clicking it.

    The lists' buttons changed their markup across Django versions, and the double-click
    didn't. Focusing a list scrolls all of it into view, which would move the option away
    between the clicks, and Django 3.2 moves only an option the double-click landed on. So
    the whole list is brought into view first.
    """
    option.locator("xpath=ancestor::select").scroll_into_view_if_needed()
    option.dblclick()


def _values(field: ControlField, value: Any) -> list[Any]:
    """The values a control of several choices is filled with: those of a list or another
    iterable, none for ``None``. A lone value is refused, so it is written as ``[value]``."""
    # A text is iterable, but it is one value, never a list of its characters.
    if value is not None and (
        isinstance(value, (str, bytes, Model)) or not isinstance(value, Iterable)
    ):
        raise TypeError(
            f"The field {field.name!r} takes a list of values or None, not {value!r}. "
            f"A single value is written as [value]."
        )
    return list(value or [])


def _choice(option: Locator) -> FieldChoice:
    """The ``FieldChoice`` an ``<option>`` stands for."""
    return FieldChoice(option.get_attribute("value") or "", text_of(option))


def _css_string(text: str) -> str:
    """``text`` as a quoted CSS string, for an attribute selector."""
    return '"' + text.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _can_fill(value: Any, kind: type) -> bool:
    """Whether ``value`` can fill the input for a ``kind``: it's a ``kind``, text or ``None``."""
    return value is None or isinstance(value, (kind, str))


def _part_text(value: datetime.date | datetime.time | str | None) -> str:
    """What to type for one half of a date-time pair."""
    if value is None:
        return ""
    if isinstance(value, str):
        return value
    return value.isoformat()
