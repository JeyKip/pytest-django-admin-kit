"""The validation errors a create or edit form shows after the admin rejected it.

The admin shows them at three levels, and each is read on its own: the summary
notice above the form, the errors of the form as a whole, and the errors of each field.
A form of an inline has the last two, and its inline has errors of its own. A changelist
with editable cells has the notice and errors of its own, and each row's form has the last
two.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING, Callable

from playwright.sync_api import Locator

from .rendered import text_of

if TYPE_CHECKING:
    from .fields import ControlField, Fields


class FormErrors:
    """The errors of one form, as a whole and by field, read from the page each time they
    are asked for.

    ``non_field_items`` gives the items of the list the admin shows the form's own errors in,
    and ``fields`` the form's fields. Both fail when the browser no longer shows the page the
    form is on.
    """

    def __init__(
        self,
        non_field_items: Callable[[], Locator],
        fields: Callable[[], Mapping[str, ControlField]],
    ) -> None:
        self._find_non_field_errors = non_field_items
        self._get_fields = fields

    @property
    def non_field(self) -> list[str]:
        """The errors of the form as a whole rather than of one field, in order."""
        return [text_of(item) for item in self._find_non_field_errors().all()]

    @property
    def fields(self) -> dict[str, list[str]]:
        """The errors of each field that has any, by field name, in the order the admin
        presents the fields. One field's errors are read from it: ``field.errors``."""
        fields = self._get_fields()
        return {name: errors for name, field in fields.items() if (errors := field.errors)}

    def __bool__(self) -> bool:
        return bool(self.non_field or self.fields)

    def __repr__(self) -> str:
        return f"FormErrors(non_field={self.non_field!r}, fields={self.fields!r})"


class ValidationErrors(FormErrors):
    """The errors the page's own form shows, with the notice above it.

    ``form`` gives the form element and ``fields`` the form's fields; both fail when the
    browser no longer shows the page the form is on.
    """

    def __init__(self, form: Callable[[], Locator], fields: Callable[[], Fields]) -> None:
        # The form's own list is a direct child of the form's one div, which leaves out
        # the lists of the inline formsets next to it.
        super().__init__(
            lambda: form().locator(":scope > div > ul.errorlist.nonfield > li"), fields
        )
        self._form = form

    @property
    def banner(self) -> str:
        """The notice the admin shows above a rejected form, or ``""`` when it shows none.

        Its wording depends on how many errors there are, so a test that only cares that
        the form was rejected asserts that it is there. It shows for errors in an inline too.
        It is not one of the ``non_field`` errors, though the admin shows those right under it.
        """
        notice = self._form().locator("p.errornote")
        return text_of(notice) if notice.count() else ""

    def __bool__(self) -> bool:
        return bool(self.banner) or super().__bool__()

    def __repr__(self) -> str:
        return (
            f"ValidationErrors(banner={self.banner!r}, non_field={self.non_field!r}, "
            f"fields={self.fields!r})"
        )


class ChangelistErrors:
    """The errors a changelist shows above its rows after a save the admin rejected: the
    notice, and the errors of the rows together rather than of one row, such as two rows
    given the same unique value. A row's own errors are in ``row.form.errors``.

    ``content`` gives the page's main content, and fails when the browser no longer shows
    the page.
    """

    def __init__(self, content: Callable[[], Locator]) -> None:
        self._content = content

    @property
    def banner(self) -> str:
        """The notice the admin shows above a rejected changelist, or ``""`` when it shows none.

        Its wording depends on how many errors there are, in the rows and above them.
        """
        notice = self._content().locator(":scope > p.errornote")
        return text_of(notice) if notice.count() else ""

    @property
    def non_form(self) -> list[str]:
        """The errors of the rows together, in order, shown right under the notice."""
        items = self._content().locator(":scope > p.errornote + ul.errorlist > li")
        return [text_of(item) for item in items.all()]

    def __bool__(self) -> bool:
        return bool(self.banner or self.non_form)

    def __repr__(self) -> str:
        return f"ChangelistErrors(banner={self.banner!r}, non_form={self.non_form!r})"
