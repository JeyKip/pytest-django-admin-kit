"""The inlines of an admin form: the formsets the admin draws under the form's own fields,
tabular or stacked, which edit the objects that belong to the one on the page.

An inline is addressed by the prefix its formset posts, never by the heading shown over it,
the way a field is addressed by its name.
"""

from __future__ import annotations

import re
from typing import TYPE_CHECKING, Any, Callable, Dict

from django.contrib.admin import ModelAdmin
from django.contrib.admin.options import InlineModelAdmin
from django.db.models import Model
from django.db.models.fields.reverse_related import ForeignObjectRel
from playwright.sync_api import Locator

from ._html import css_classes
from .errors import FormErrors
from .fields import (
    Fields,
    Fieldset,
    PagePopulationMode,
    _field_names,
    _FieldCategoriesMixin,
    _fields_in_mode,
    _populate,
    _TabularField,
)
from .rendered import text_of

if TYPE_CHECKING:
    from .normalize import Normalizers
    from .pages import FormPage
    from .widgets import Widgets

# The forms among the elements of an inline whose id starts with its prefix, as pairs of the
# element's position and the prefix the form's controls post under, such as "lines-0".
#
# A form's id is "<prefix>-<number>". Other elements there have such an id too: the heading
# ("<prefix>-heading"), the template the admin copies new forms from ("<prefix>-empty"), and the
# forms of an inline nested in a form by a third-party app ("<prefix>-0-items-0"). They are all
# left out. A CSS selector can't say "a number", so the ids are checked here, in one browser call
# rather than one per element. Only the ids are used, not the classes the admin gives a form:
# Django's own script needs the ids to add and number forms, so a custom inline template keeps
# them, but it may give its forms other classes.
#
# One exception: Django 3.2 gives the id "<prefix>-empty" to the last form whenever the user may
# not add, when the admin draws no template. Its controls still post under its number. Only the
# template has the class `empty-form`, so that class tells the two apart.
_FORMS = """(elements, prefix) => {
    const forms = [];
    elements.forEach((element, position) => {
        const rest = element.id.slice(prefix.length + 1);
        if (/^[0-9]+$/.test(rest)) {
            forms.push([position, element.id]);
        } else if (rest === "empty" && !element.classList.contains("empty-form")) {
            forms.push([position, `${prefix}-${forms.length}`]);
        }
    });
    return forms;
}"""


class Inline:
    """One inline of a form, the formset posted under ``prefix``.

    ``element`` is the box the admin draws around the whole inline. ``parent_admin`` is the
    model admin of the form the inline is on. ``check`` is run before every read, and fails
    when the browser no longer shows the page the inline is on. The other arguments are what
    the fields of its forms are built with, as ``ControlField`` describes them.
    """

    def __init__(
        self,
        element: Locator,
        prefix: str,
        *,
        parent_admin: ModelAdmin,
        language: str,
        check: Callable[[], None],
        normalizers: Normalizers,
        widgets: Widgets,
        page: FormPage,
    ) -> None:
        self._element = element
        self._prefix = prefix
        self._parent_admin = parent_admin
        self._language = language
        self._check = check
        self._normalizers = normalizers
        self._widgets = widgets
        self._page = page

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

    @property
    def forms(self) -> list[InlineForm]:
        """The inline's forms, in the order the admin shows them: the ones for saved objects
        first, then the empty ones. The hidden template the admin copies new forms from is
        not one of them.
        """
        self._check()
        candidates = self._element.locator(f'[id^="{self._prefix}-"]')
        found = candidates.evaluate_all(_FORMS, self._prefix)
        model = _inline_model(self._parent_admin, self._prefix)
        admin = _inline_admin(self._parent_admin, self._prefix, model)
        tabular = self._element.get_attribute("data-inline-type") == "tabular"
        form_class: type[InlineForm] = _TabularInlineForm if tabular else _StackedInlineForm
        box = self._box
        return [
            form_class(
                candidates.nth(position),
                prefix,
                box=box,
                model=model,
                language=self._language,
                check=self._check,
                normalizers=self._normalizers,
                model_admin=admin,
                widgets=self._widgets,
                page=self._page,
            )
            for position, prefix in found
        ]

    @property
    def total_forms(self) -> int:
        """How many forms the inline has now, saved and empty, as many as ``forms`` lists."""
        return self._form_count("TOTAL_FORMS")

    @property
    def initial_forms(self) -> int:
        """How many of the forms stand for saved objects."""
        return self._form_count("INITIAL_FORMS")

    @property
    def min_forms(self) -> int:
        """The fewest forms the admin asks for, its ``min_num``, or ``0`` when it sets none."""
        return self._form_count("MIN_NUM_FORMS")

    @property
    def max_forms(self) -> int:
        """The most forms the admin allows, its ``max_num``.

        It is ``1000``, Django's own default, when the admin sets none, and ``0`` for a user who
        may not add objects to the inline. Saved objects are all shown, even above the maximum.
        """
        return self._form_count("MAX_NUM_FORMS")

    @property
    def can_add(self) -> bool:
        """Whether the inline offers its "Add another" link.

        It offers none once it has ``max_forms`` forms, nor to a user who may not add objects
        to it. A collapsed inline still offers its link, since the user can open the inline.
        """
        self._check()
        link = self._add_link
        if link.count() == 0:
            return False
        # At the maximum the admin's script hides the element around the link. A collapsed
        # inline hides the link too, so only the script's own hiding is checked.
        return bool(link.evaluate("link => link.parentElement.style.display !== 'none'"))

    @property
    def errors(self) -> list[str]:
        """The errors the admin shows at the top of the inline, in order, or ``[]`` when it
        shows none.

        These errors don't belong to any one form. They come from rules that look at all the
        forms together, such as "the same product is in two lines" or "an order needs at least
        one line". The errors of one form are in that form's ``errors``.
        """
        self._check()
        # The admin shows them in a list at the top of the inline's box, the fieldset under the
        # heading. From Django 5.1 that box can fold, and then the list is in its <details>.
        # Only the box's direct children are searched, which leaves out the lists of the forms.
        items = self._box.native.locator(
            ":scope > ul.errorlist > li, :scope > details > ul.errorlist > li"
        )
        return [text_of(item) for item in items.all()]

    def add(self) -> InlineForm:
        """Click "Add another", and return the empty form it adds, the last of ``forms``.

        An inline that shows no such link raises ``LookupError``, and nothing is clicked.
        """
        if not self.can_add:
            maximum = self.max_forms
            if maximum == 0:
                reason = "The user may not add to it, or its admin sets max_num to 0."
            else:
                reason = f"It has {self.total_forms} forms, and its maximum is {maximum}."
            raise LookupError(f"The inline {self._prefix!r} offers no way to add a form. {reason}")
        self._box._reveal_fields()
        self._add_link.click()
        return self.forms[-1]

    @property
    def _box(self) -> Fieldset:
        # The fieldset under the inline's heading, which holds its forms. A stacked inline
        # draws it right inside the group, a tabular one inside a wrapper. Its own fields are
        # never read, so the parent's admin stands in for the one that draws it.
        element = self._element.locator(":scope > fieldset, :scope > div > fieldset").first
        return Fieldset(
            element,
            language=self._language,
            check=self._check,
            normalizers=self._normalizers,
            model_admin=self._parent_admin,
            widgets=self._widgets,
            page=self._page,
        )

    @property
    def _add_link(self) -> Locator:
        # The admin's script draws the link after the forms. An inline nested in a form by a
        # third-party app has a link of its own, which comes before this one. At the maximum
        # the script hides the link rather than removing it.
        return self._element.locator(".add-row a").last

    def _form_count(self, name: str) -> int:
        # The admin posts these numbers in hidden inputs next to the forms, and its script
        # keeps the total up to date when the user adds or removes a form.
        self._check()
        return int(self._element.locator(f'input[name="{self._prefix}-{name}"]').input_value())

    def __repr__(self) -> str:
        return f"Inline({self._prefix!r})"


class InlineForm(_FieldCategoriesMixin):
    """One form of an inline, the one at its position. A tabular inline and a stacked one draw
    their forms differently, so each has a class of its own built on this one.

    ``element`` is the row or the box the admin draws the form in, and ``prefix`` the one its
    controls post under, such as ``"lines-0"``. ``box`` is the fieldset of the inline the form
    is in, opened before the form is changed when it is collapsed. ``model`` is the model the
    inline edits, or ``None`` when it is not known. ``check`` is run before every read. The
    other arguments are what the form's fields are built with, as ``ControlField`` describes them.
    """

    def __init__(
        self,
        element: Locator,
        prefix: str,
        *,
        box: Fieldset,
        model: type[Model] | None,
        language: str,
        check: Callable[[], None],
        normalizers: Normalizers,
        model_admin: ModelAdmin | InlineModelAdmin,
        widgets: Widgets,
        page: FormPage,
    ) -> None:
        self._element = element
        self._prefix = prefix
        self._box = box
        self._model = model
        self._language = language
        self._check = check
        self._normalizers = normalizers
        self._model_admin = model_admin
        self._widgets = widgets
        self._page = page

    @property
    def native(self) -> Locator:
        """The form's row or box, unwrapped, for anything the package does not model."""
        return self._element

    @property
    def object(self) -> Any:
        """The saved instance the form stands for, or ``None`` for an empty form.

        It is the instance whose primary key the form posts. The database is asked each time,
        so the instance is as it is stored now.
        """
        self._check()
        if self._model is None:
            return None
        # Every form posts its object's primary key in a hidden input, which is empty in a
        # form that stands for no object yet.
        name = f"{self._prefix}-{self._model._meta.pk.name}"
        pk = self._element.locator(f'input[name="{name}"]')
        value = pk.input_value() if pk.count() else ""
        return self._model._default_manager.get(pk=value) if value else None

    @property
    def fields(self) -> Fields:
        """The form's fields, by name, in the order the admin presents them, read like the
        fields of the page's own form.

        A field is addressed by its name without the form's prefix: ``"quantity"``, not
        ``"lines-0-quantity"``. A field the admin renders hidden is not here, as on the page.
        """
        self._check()
        return self._read_fields()

    @property
    def errors(self) -> FormErrors:
        """The validation errors the form shows: its own as a whole, and those of each field.
        None until the admin rejects the page."""
        self._check()
        return FormErrors(self._non_field_error_items, lambda: self.fields)

    def populate(
        self,
        source: Any = None,
        mode: PagePopulationMode = PagePopulationMode.ALL,
        /,
        **values: Any,
    ) -> None:
        """Fill the form from ``source``, from ``values``, or from both, by the rules of
        ``FormPage.populate``.

        ``source`` is a dictionary read by field name, or any object read by attribute, such
        as an unsaved instance of the inline's model. A keyword wins over the source for its
        field. ``mode`` narrows the fields filled to the required or the optional ones. A field
        the user may only read is passed over.
        """
        _populate(_fields_in_mode(self.fields, mode), source, values)

    @property
    def can_delete(self) -> bool:
        """Whether the form has a delete box.

        The admin draws one only in a form for a saved object, when the user may delete it and
        the inline admin's ``can_delete`` allows it.
        """
        self._check()
        return self._delete_box.count() > 0

    @property
    def marked_for_deletion(self) -> bool:
        """Whether the form's delete box is checked, so that saving the page deletes the form's
        object. ``False`` for a form without a box."""
        return self.can_delete and self._delete_box.is_checked()

    def mark_for_deletion(self) -> None:
        """Check the form's delete box. The object is deleted once the page is saved.

        A box checked already stays checked. A form without a box raises ``LookupError``.
        """
        if not self.can_delete:
            raise LookupError(
                f"The inline form {self._prefix!r} has no delete box. Only a form for a saved "
                "object has one, when the user may delete it and the inline admin's can_delete "
                "allows it."
            )
        self._box._reveal_fields()
        self._delete_box.check()

    @property
    def _delete_box(self) -> Locator:
        return self._element.locator(f'input[name="{self._prefix}-DELETE"]')

    def _read_fields(self) -> Fields:
        """The form's fields, found the way its kind of inline draws them."""
        raise NotImplementedError

    def _non_field_error_items(self) -> Locator:
        """The items of the errors the form shows as a whole, found the way its kind of inline
        draws them."""
        raise NotImplementedError


class Inlines(Dict[str, Inline]):
    """The inlines of a form, by prefix, in the order the admin shows them.

    A plain dict, like ``Fields``. Only a miss says more than a bare ``KeyError`` would.
    """

    def __missing__(self, key: str) -> Inline:
        raise KeyError(
            f"No inline with the prefix {key!r} here. Inlines: "
            f"{', '.join(repr(prefix) for prefix in self) or 'none'}."
        )


class _TabularInlineForm(InlineForm):
    """A form of a tabular inline: a row of the inline's table. It takes the arguments
    ``InlineForm`` takes."""

    def _read_fields(self) -> Fields:
        # Each field is drawn in a cell of the row. The cell's heading is the one at the same
        # position. It is not found by name, since the admin doesn't give the heading of a
        # function in `readonly_fields` the name it gives the cell.
        headers = self._element.locator("xpath=ancestor::table[1]/thead/tr/th")
        fields = Fields()
        for position, cell in enumerate(self._element.locator(":scope > td").all()):
            if "hidden" in css_classes(cell):
                continue
            for name in _field_names(cell):
                fields[name] = _TabularField(
                    cell,
                    name,
                    header=headers.nth(position),
                    language=self._language,
                    check=self._check,
                    normalizers=self._normalizers,
                    model_admin=self._model_admin,
                    widgets=self._widgets,
                    page=self._page,
                    fieldset=self._box,
                    html_name=f"{self._prefix}-{name}",
                )
        return fields

    def _non_field_error_items(self) -> Locator:
        self._check()
        # A row has no room for them, so the admin shows them in a row of their own, right
        # before the form's row.
        errors_row = self._element.locator(
            "xpath=preceding-sibling::tr[1][contains(concat(' ', @class, ' '), "
            "' row-form-errors ')]"
        )
        return errors_row.locator("ul.errorlist > li")


class _StackedInlineForm(InlineForm):
    """A form of a stacked inline: a box of its own, under the one before it. It takes the
    arguments ``InlineForm`` takes."""

    def _read_fields(self) -> Fields:
        # The fields are drawn in fieldsets, the way the page's own form draws them.
        fields = Fields()
        for element in self._element.locator(":scope > fieldset.module").all():
            fieldset = _StackedFormFieldset(
                element,
                language=self._language,
                check=self._check,
                normalizers=self._normalizers,
                model_admin=self._model_admin,
                widgets=self._widgets,
                page=self._page,
                prefix=self._prefix,
                inline_box=self._box,
            )
            fields.update(fieldset.fields)
        return fields

    def _non_field_error_items(self) -> Locator:
        self._check()
        # They are at the top of the form, under its heading.
        return self._element.locator(":scope > ul.errorlist > li")


class _StackedFormFieldset(Fieldset):
    """A fieldset of a stacked inline form. The admin draws it inside the inline's box, so a
    collapsed box is opened before the fieldset itself.

    ``inline_box`` is the box of the inline the form is in. The other arguments are the ones
    ``Fieldset`` takes.
    """

    def __init__(
        self,
        element: Locator,
        *,
        inline_box: Fieldset,
        language: str,
        check: Callable[[], None],
        normalizers: Normalizers,
        model_admin: ModelAdmin,
        widgets: Widgets,
        page: FormPage,
        prefix: str,
    ) -> None:
        super().__init__(
            element,
            language=language,
            check=check,
            normalizers=normalizers,
            model_admin=model_admin,
            widgets=widgets,
            page=page,
            prefix=prefix,
        )
        self._inline_box = inline_box

    def _reveal_fields(self) -> None:
        self._inline_box._reveal_fields()
        super()._reveal_fields()


def _inline_model(parent_admin: ModelAdmin, prefix: str) -> type[Model] | None:
    """The model an inline on a form of ``parent_admin`` edits, found from the inline's
    ``prefix``, or ``None`` when it can't be told.

    It is the model of the class in the parent admin's ``inlines`` that posts under ``prefix``.
    A project's ``get_inlines()`` can return other classes, so without one the model is found
    from the relation ``prefix`` names, when the relations with that name all point from one
    model.
    """
    declared = _declared_inline(parent_admin, prefix)
    if declared is not None:
        model: type[Model] = declared.model
        return model
    relations = _relations(parent_admin.model)
    named = {relation.related_model for name, relation in relations if name == prefix}
    if not named:
        # The prefix of a second and third inline of a relation has "-2", "-3" added, and so
        # does the prefix of every inline of a relation without a name.
        base = re.sub(r"-[0-9]+$", "", prefix)
        named = {relation.related_model for name, relation in relations if name == base}
    return named.pop() if len(named) == 1 else None


def _inline_admin(
    parent_admin: ModelAdmin, prefix: str, inline_model: type[Model] | None
) -> ModelAdmin | InlineModelAdmin:
    """The inline admin that draws the inline posted under ``prefix`` on a form of
    ``parent_admin``, which decides what its rendered-only fields show for an empty value.

    It is the class in the parent admin's ``inlines`` that posts under ``prefix``. A project's
    ``get_inlines()`` can return other classes, but it needs a request, which the package does
    not have, so two cases are read with the wrong text:

    * a class ``get_inlines()`` returns in place of one in ``inlines`` for the same relation
      posts under the same prefix, so it is read with the text of the class it replaced;
    * a class for a relation ``inlines`` has no class for is not found. A plain inline admin for
      ``inline_model`` stands in, which shows the site's text, as an inline admin that sets none
      does.

    With the default rules both still read as the text shown. Only a project that replaces the
    ``empty`` rule sees the difference. When even the model is not known, the parent admin
    stands in.
    """
    declared = _declared_inline(parent_admin, prefix)
    if declared is not None:
        return declared(parent_admin.model, parent_admin.admin_site)
    if inline_model is None:
        return parent_admin

    # Django reads an inline's model from its class, so the stand-in needs a class of its own.
    class StandInInline(InlineModelAdmin):  # type: ignore[misc]
        model = inline_model

    return StandInInline(parent_admin.model, parent_admin.admin_site)


def _declared_inline(parent_admin: ModelAdmin, prefix: str) -> type[InlineModelAdmin] | None:
    """The class in the inlines ``parent_admin`` declares that posts under ``prefix``, or
    ``None`` when none does.

    Each class posts under the name of the relation it edits, and the admin adds "-2", "-3" to
    the second and third class of the same relation. A relation hidden with a "+" has no name,
    so the admin adds "-1" to its first class too.
    """
    relations = _relations(parent_admin.model)
    seen: dict[str, int] = {}
    inline_class: type[InlineModelAdmin]
    for inline_class in parent_admin.inlines:
        # The relations of the parent the class can edit. A valid inline has exactly one. It
        # has several only when its model has more than one foreign key to the parent and the
        # inline sets no `fk_name` to pick one, which Django refuses at startup. It has none
        # for a generic inline, which points at the parent through a content type rather than
        # a foreign key. Neither gives a prefix to compare with.
        names = [
            name
            for name, relation in relations
            if relation.related_model is inline_class.model
            and inline_class.fk_name in (None, relation.field.name)
        ]
        if len(names) != 1:
            continue
        name = names[0]
        count = seen.get(name, 0) + 1
        seen[name] = count
        # The first class of a relation posts under the relation's name. A later one has its
        # number added, and so has the first one of a relation without a name.
        own_prefix = name
        if count > 1 or not name:
            own_prefix = f"{name}-{count}"
        if own_prefix == prefix:
            return inline_class
    return None


def _relations(parent_model: type[Model]) -> list[tuple[str, ForeignObjectRel]]:
    """The relations an inline on a form for ``parent_model`` can edit, with the prefix the
    admin gives an inline of each: the relation's name on the parent's side, without a "+".

    An inline edits the objects whose foreign key, or one-to-one key, points at the parent. A
    list rather than a dict, since every relation hidden with a "+" has the same empty name.
    """
    return [
        ((relation.get_accessor_name() or "").replace("+", ""), relation)
        for relation in parent_model._meta.get_fields(include_hidden=True)
        if isinstance(relation, ForeignObjectRel) and (relation.one_to_many or relation.one_to_one)
    ]
