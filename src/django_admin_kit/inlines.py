"""The inlines of an admin form: the formsets the admin draws under the form's own fields,
tabular or stacked, which edit the objects that belong to the one on the page.

An inline is addressed by the prefix its formset posts, never by the heading shown over it,
the way a field is addressed by its name.
"""

from __future__ import annotations

from typing import Dict

from playwright.sync_api import Locator


class Inline:
    """One inline of a form, the formset posted under ``prefix``.

    ``element`` is the box the admin draws around the whole inline.
    """

    def __init__(self, element: Locator, prefix: str) -> None:
        self._element = element
        self._prefix = prefix

    @property
    def prefix(self) -> str:
        """The prefix the inline's formset posts, such as ``"lines"``: the name of the
        relation on the parent's side, with ``-2``, ``-3`` added for a second and third
        inline of the same relation."""
        return self._prefix

    @property
    def native(self) -> Locator:
        """The inline's box, unwrapped, for anything the package does not model."""
        return self._element

    def __repr__(self) -> str:
        return f"Inline({self._prefix!r})"


class Inlines(Dict[str, Inline]):
    """The inlines of a form, by prefix, in the order the admin shows them.

    A plain dict, like ``Fields``. Only a miss says more than a bare ``KeyError`` would.
    """

    def __missing__(self, key: str) -> Inline:
        raise KeyError(
            f"No inline with the prefix {key!r} here. Inlines: "
            f"{', '.join(repr(prefix) for prefix in self) or 'none'}."
        )
