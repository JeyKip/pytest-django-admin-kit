"""The date hierarchy a changelist draws over its rows: the admin's drill-down by date.

Django draws it as a bar of links to the years, to the months of a year or to the days of a
month, with a link back up one level in front of them. Before Django 4.2 the bar is a ``ul``
with an ``li`` for each link, and from 4.2 a ``nav`` with the links side by side.
"""

from __future__ import annotations

from typing import Callable

from playwright.sync_api import Locator, Page

# The bar Django draws for `date_hierarchy`, on every version.
_BAR = "#changelist .toplinks"

# The labels of the dates at the level shown, in order. Each is an `li` before Django 4.2, and a
# link or, for the day shown, plain text from 4.2. The link back up one level is left out, and so
# is the bar's own label from Django 5.0, which is in a `span`.
_CHOICES_SCRIPT = """bar => Array.from(bar.childNodes)
    .filter(node => node.nodeType === Node.TEXT_NODE
        || node.matches('li:not(.date-back), a:not(.date-back)'))
    .map(node => node.textContent)"""


class DateHierarchy:
    """The bar of date links a changelist draws over its rows for its ``date_hierarchy``,
    read each time it is used.

    ``field`` is the field the admin's ``date_hierarchy`` names, and ``shown`` gives the page
    once it is known to be the changelist the bar is on.
    """

    def __init__(self, field: str, shown: Callable[[], Page]) -> None:
        self._field = field
        self._shown = shown

    @property
    def field(self) -> str:
        """The field the bar narrows the records by, as the admin's ``date_hierarchy`` names
        it, such as ``"released_on"``, or ``"order__placed_at"`` across a relation."""
        return self._field

    @property
    def native(self) -> Locator:
        """The bar, unwrapped, for anything the package does not model."""
        bar = self._shown().locator(_BAR)
        if not bar.count():
            raise LookupError("The page no longer shows a date hierarchy.")
        return bar.first

    @property
    def choices(self) -> list[str]:
        """The labels of the dates at the level shown, in order, as the page shows them.

        They are the years, the months of a year, such as ``"March 2026"``, or the days of a
        month, such as ``"March 17"``. Once a day is chosen, it is the one label. ``[]`` when
        no record has a date.
        """
        texts: list[str] = self.native.evaluate(_CHOICES_SCRIPT)
        labels = [" ".join(text.split()) for text in texts]
        return [label for label in labels if label]

    def __repr__(self) -> str:
        return f"DateHierarchy({self._field!r})"


def _draws_date_hierarchy(page: Page) -> bool:
    """Whether ``page`` draws the bar of date links."""
    return page.locator(_BAR).count() > 0
