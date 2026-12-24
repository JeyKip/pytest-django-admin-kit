from decimal import Decimal

from django import forms
from django.contrib import admin, messages
from django.contrib.admin.widgets import FilteredSelectMultiple
from django.core.validators import RegexValidator
from django.db.models import CharField
from django.http import HttpResponseRedirect
from django.urls import reverse
from django.utils.html import format_html
from django.utils.safestring import mark_safe

from .models import Bundle, Category, Delivery, Feed, Manual, Order, OrderLine, Product
from .widgets import ParagraphInput, Shelf, SwatchPicker

# A message level between Django's warning (30) and error (40), with no tag of its own.
REFRESHED = 35


class ProductForm(forms.ModelForm):
    # A field the admin renders hidden: posted with the form, never shown, the way a
    # value a script or the view fills in is carried.
    source = forms.CharField(widget=forms.HiddenInput, required=False, initial="admin")

    class Meta:
        model = Product
        fields = "__all__"

    # The model lets the release date be blank; the form requires it. That gives the
    # suite a field that only the rendered form can tell is required. Set here rather
    # than by redeclaring the field, so the admin's date widget stays. A user who may
    # only view gets a form with no fields at all, hence the check.
    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        if "released_on" in self.fields:
            self.fields["released_on"].required = True
        # Two rules a SKU can break at once, so a field has more than one error.
        if "sku" in self.fields:
            self.fields["sku"].validators = [
                *self.fields["sku"].validators,
                RegexValidator(r"^SKU-", 'A SKU must start with "SKU-".'),
                RegexValidator(r"\s", "A SKU must not contain spaces.", inverse_match=True),
            ]

    # A rule about two fields together, so the form has an error that belongs to no
    # single field.
    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("featured") and not cleaned_data.get("is_active"):
            raise forms.ValidationError("A featured product must be active.")
        return cleaned_data


class StockFilter(admin.SimpleListFilter):
    """A filter of the project's own, named after a parameter that is no field's."""

    title = "stock level"
    parameter_name = "stock"

    def lookups(self, request, model_admin):
        return ("low", "Low"), ("high", "High")

    def queryset(self, request, queryset):
        if self.value() == "low":
            return queryset.filter(quantity__lt=5)
        if self.value() == "high":
            return queryset.filter(quantity__gte=5)
        return queryset


class StatusFilter(admin.SimpleListFilter):
    """A filter of the project's own without "All", as a filter that always has a value is
    often written, so every one of its links sends its parameter. `ProductAdmin` doesn't
    list it; the tests that need it do."""

    title = "status"
    parameter_name = "status"

    def lookups(self, request, model_admin):
        return ("active", "Active"), ("inactive", "Inactive")

    def choices(self, changelist):
        for lookup, title in self.lookup_choices:
            yield {
                "selected": self.value() == lookup,
                "query_string": changelist.get_query_string({self.parameter_name: lookup}),
                "display": title,
            }

    def queryset(self, request, queryset):
        if self.value() == "active":
            return queryset.filter(is_active=True)
        if self.value() == "inactive":
            return queryset.filter(is_active=False)
        return queryset


class PriceRangeFilter(admin.FieldListFilter):
    """A filter of the project's own on a field, whose links each send two parameters, the
    way a date filter's do. `ProductAdmin` doesn't list it; the tests that need it do."""

    bands = (("Under 10", "0", "10"), ("10 to 100", "10", "100"))

    def __init__(self, field, request, params, model, model_admin, field_path):
        self.since = f"{field_path}__gte"
        self.until = f"{field_path}__lt"
        super().__init__(field, request, params, model, model_admin, field_path)

    def expected_parameters(self):
        return [self.since, self.until]

    def choices(self, changelist):
        # From Django 5.0 a parameter's value is the list of the values sent for it.
        used = {
            name: value[-1] if isinstance(value, list) else value
            for name, value in self.used_parameters.items()
        }
        yield {
            "selected": not used,
            "query_string": changelist.get_query_string(remove=[self.since, self.until]),
            "display": "All",
        }
        for label, since, until in self.bands:
            band = {self.since: since, self.until: until}
            yield {
                "selected": used == band,
                "query_string": changelist.get_query_string(band),
                "display": label,
            }


class PriceInputFilter(PriceRangeFilter):
    """The same filter drawn as two inputs and a button, as range filters often are, so it
    has no links to pick from."""

    template = "shop/price_input_filter.html"


@admin.register(Product)
class ProductAdmin(admin.ModelAdmin):
    form = ProductForm
    list_display = (
        "name",
        "sku",
        "price",
        "is_active",
        "featured",
        "released_on",
        "is_released",
        "price_with_tax",
        "documents",
    )
    # A boolean, a date, a relation and a filter of the project's own.
    list_filter = ("is_active", "released_on", "category", StockFilter)
    search_fields = ("name", "sku")
    empty_value_display = "(none)"
    # A field every user gets rendered only, next to the ones an editor may fill, and
    # one named after a method rather than a model field.
    readonly_fields = ("price_with_tax",)
    # The sku and the price share a line, so the form has a line with several fields
    # on it as well as the usual one field per line.
    fields = (
        "name",
        ("sku", "price"),
        "quantity",
        "is_active",
        "featured",
        "released_on",
        "category",
        "source",
        "price_with_tax",
    )

    # A bool the admin renders as text, because the column does not ask for the
    # icon. It sorts by the release date, so the changelist has a method column the
    # user can sort by.
    @admin.display(description="Released", ordering="released_on")
    def is_released(self, product):
        return product.released_on is not None

    # A column that is no model field and cannot be sorted, so the suite has one the
    # admin renders differently from the rest. On the add page it sees a product with
    # no price yet, and shows the empty value the way the admin would for a field.
    @admin.display(description="Price with tax")
    def price_with_tax(self, product):
        if product.price is None:
            return self.get_empty_value_display()
        return product.price * Decimal("1.2")

    # A cell with more than one link, to files rather than admin pages.
    @admin.display(description="Documents")
    def documents(self, product):
        return format_html(
            '<a href="/media/{sku}/datasheet.pdf">Datasheet</a> '
            '<a href="/media/{sku}/manual.pdf">Manual</a>',
            sku=product.sku,
        )

    # Actions of the project's own next to the admin's "Delete selected": one that changes the
    # selected records and comes back to the changelist, and one that leads to another page.
    # Both need the change permission, so a user who may only view is offered no action at all.
    actions = ("mark_inactive", "open_first")

    @admin.action(
        description="Mark selected %(verbose_name_plural)s as inactive", permissions=("change",)
    )
    def mark_inactive(self, request, queryset):
        count = queryset.update(is_active=False)
        self.message_user(request, f"{count} products were marked as inactive.", messages.SUCCESS)

    @admin.action(description="Open the first selected product", permissions=("change",))
    def open_first(self, request, queryset):
        return HttpResponseRedirect(
            reverse(
                "admin:shop_product_change",
                args=[queryset.first().pk],
                current_app=self.admin_site.name,
            )
        )

    # A released product stays on record. This gives the suite one page whose answer
    # depends on the object, not only on the user.
    def has_delete_permission(self, request, obj=None):
        if obj is not None and obj.released_on is not None:
            return False
        return super().has_delete_permission(request, obj)


# An admin that copies a record: its edit page offers "Save as new" in place of "Save and
# add another". Its edit page also has a button of the project's own, "Refresh", added by
# the feed's `submit_line.html`.
@admin.register(Feed)
class FeedAdmin(admin.ModelAdmin):
    save_as = True
    # The mode is left out, so the changelist has a field column the user cannot sort by.
    sortable_by = ("source", "refreshed_at", "refresh_time")
    # A field with choices, a date-time and a time, each read by a rule of its own, a method
    # the admin draws as a boolean icon, and one with an empty value of its own.
    list_display = (
        "source",
        "mode",
        "refreshed_at",
        "refresh_time",
        "refreshed",
        "last_refreshed",
    )
    # Fieldsets with a name and without, with a description and without, holding the
    # fields in the order the admin would show them anyway. A name marked safe keeps its
    # markup, as a description does. The schedule starts collapsed.
    fieldsets = (
        (None, {"fields": ("source", "mode", "section", "categories")}),
        (
            "Schedule",
            {
                "classes": ("collapse",),
                "description": "When the feed last ran, and the time it runs <em>each day</em>.",
                "fields": ("refreshed_at", "refresh_time"),
            },
        ),
        (mark_safe("Appearance <em>on the page</em>"), {"fields": ("color",)}),
    )
    radio_fields = {"mode": admin.HORIZONTAL, "section": admin.VERTICAL}  # noqa: RUF012

    # The color is picked with a widget of the project's own, which the package does not
    # know.
    def formfield_for_dbfield(self, db_field, request, **kwargs):
        if db_field.name == "color":
            kwargs["widget"] = SwatchPicker
        return super().formfield_for_dbfield(db_field, request, **kwargs)

    # A feed that has been refreshed keeps its mode, so one field is read-only on some edit
    # pages and editable on others, through the admin's code rather than its settings.
    def get_readonly_fields(self, request, obj=None):
        if obj is not None and obj.refreshed_at is not None:
            return ("mode",)
        return super().get_readonly_fields(request, obj)

    @admin.display(boolean=True, description="Refreshed")
    def refreshed(self, feed):
        return feed.refreshed_at is not None

    @admin.display(description="Last refreshed", empty_value="never")
    def last_refreshed(self, feed):
        return feed.refreshed_at

    # Messages of the project's own next to the admin's. A source like "new feed.txt" gets
    # both warnings and then the admin's success message: several messages of one level,
    # and several levels, on one page. Each warning carries an extra tag, which is not part
    # of its level; the second one's is "info", which happens to be the name of a level.
    def save_model(self, request, obj, form, change):
        super().save_model(request, obj, form, change)
        if not obj.source.endswith(".csv"):
            self.message_user(
                request, "The source should be a CSV file.", messages.WARNING, extra_tags="source"
            )
        if " " in obj.source:
            self.message_user(
                request,
                "The source should not contain spaces.",
                messages.WARNING,
                extra_tags="info",
            )

    # "Refresh" saves as usual, then shows the feed's history rather than the changelist a
    # plain save leads to, so a test sees that this code answered it. It says so at level
    # 35, which Django has no tag for, so the message has no level until a project adds one.
    def response_change(self, request, obj):
        if "_refresh" in request.POST:
            self.message_user(request, "The feed was refreshed.", REFRESHED)
            return HttpResponseRedirect(
                reverse("admin:shop_feed_history", args=[obj.pk], current_app=self.admin_site.name)
            )
        return super().response_change(request, obj)


class CategoryForm(forms.ModelForm):
    # A form-only field drawn as two inputs by a widget of the project's own, so the suite
    # has a control no built-in widget class recognizes. Not required, so saving a
    # category is unchanged.
    shelf = forms.CharField(widget=Shelf, required=False)
    # A form-only field drawn as `filter_horizontal` draws one, which the admin's script
    # turns into two lists. Not required either.
    see_also = forms.ModelMultipleChoiceField(
        Category.objects.all(),
        required=False,
        widget=FilteredSelectMultiple("see also", is_stacked=False),
    )

    class Meta:
        model = Category
        fields = "__all__"


# A changelist whose rows link to nothing, so the suite has one without a change link.
@admin.register(Category)
class CategoryAdmin(admin.ModelAdmin):
    form = CategoryForm
    list_display = ("name",)
    list_display_links = None
    # The shelf in a collapsed fieldset, so a fill that fails can be seen to leave it
    # collapsed.
    fieldsets = (
        (None, {"fields": ("name", "see_also")}),
        ("Placement", {"classes": ("collapse",), "fields": ("shelf",)}),
    )


admin.site.register(Manual)


# Many-to-many fields drawn as the two lists the admin's script builds: side by side for the
# categories, stacked for the sections. The lead and the add-ons are searched for, one product
# and several, which the product admin's search fields allow. The replacement and the spares
# are typed in as ids, one and several.
@admin.register(Bundle)
class BundleAdmin(admin.ModelAdmin):
    filter_horizontal = ("categories",)
    filter_vertical = ("sections",)
    autocomplete_fields = ("lead", "add_ons")
    raw_id_fields = ("replacement", "spares")


class OrderLineForm(forms.ModelForm):
    """Asks for a note on a large line, so a line form can be rejected as a whole."""

    def clean(self):
        cleaned_data = super().clean()
        quantity = cleaned_data.get("quantity") or 0
        if quantity > 10 and not cleaned_data.get("note"):
            raise forms.ValidationError("A line of more than 10 needs a note.")
        return cleaned_data


class OrderLineFormSet(forms.BaseInlineFormSet):
    """Lists each product once, so the lines can be rejected together."""

    def clean(self):
        super().clean()
        products = [form.cleaned_data.get("product") for form in _kept_forms(self)]
        products = [product for product in products if product is not None]
        if len(products) != len(set(products)):
            raise forms.ValidationError("An order lists each product once.")


class DeliveryForm(forms.ModelForm):
    """Asks for a ship date on an express delivery, so a delivery form can be rejected as a
    whole."""

    def clean(self):
        cleaned_data = super().clean()
        if cleaned_data.get("service") == "express" and not cleaned_data.get("shipped_on"):
            raise forms.ValidationError("An express delivery needs a ship date.")
        return cleaned_data


class DeliveryFormSet(forms.BaseInlineFormSet):
    """Sends one delivery to each address, so the deliveries can be rejected together."""

    def clean(self):
        super().clean()
        addresses = [form.cleaned_data.get("address") for form in _kept_forms(self)]
        addresses = [address for address in addresses if address]
        if len(addresses) != len(set(addresses)):
            raise forms.ValidationError("An order sends one delivery to each address.")


class OrderLineInline(admin.TabularInline):
    model = OrderLine
    form = OrderLineForm
    formset = OrderLineFormSet
    # An order has one to three lines. The page shows one empty form more than it needs.
    min_num = 1
    max_num = 3
    extra = 1
    # A link, rendered only, next to the fields to fill. A line not saved yet has none, so it
    # shows the site's text for an empty value.
    readonly_fields = ("stock",)

    @admin.display(description="Stock")
    def stock(self, line):
        if line.pk is None:
            return self.get_empty_value_display()
        return format_html('<a href="/stock/{}/">In stock</a>', line.product_id)


class CollapsedOrderLineInline(OrderLineInline):
    """The order lines in a collapsed inline. The order admin doesn't list it; tests that need a
    collapsed tabular inline put it in place of the open one."""

    classes = ("collapse",)


class DeliveryInline(admin.StackedInline):
    model = Delivery
    form = DeliveryForm
    formset = DeliveryFormSet
    # The inline is collapsed, and so is the second fieldset of each form in it. A field in that
    # fieldset is behind two toggles, which the user opens from the outside in.
    classes = ("collapse",)
    fieldsets = (
        (None, {"fields": ("address", "shipped_on")}),
        ("Service", {"classes": ("collapse",), "fields": ("service", "tracking", "signed_by")}),
    )
    # A link and a value that is always empty, both rendered only, next to the fields to fill.
    # The empty one shows the inline's own text for an empty value.
    readonly_fields = ("tracking", "signed_by")
    empty_value_display = "(not yet)"

    @admin.display(description="Tracking")
    def tracking(self, delivery):
        if delivery.pk is None:
            return self.get_empty_value_display()
        return format_html('<a href="/track/{}/">Track</a>', delivery.pk)

    # The admin shows a method's None as "None", so the method shows the empty value itself.
    @admin.display(description="Signed by")
    def signed_by(self, delivery):
        return self.get_empty_value_display()


class ArchivedDeliveryInline(admin.StackedInline):
    """The deliveries of a closed order, which may only be read. The order admin's
    `get_inlines()` returns it, but its `inlines` does not list it, so the package can't find
    it. It sets no text for an empty value, so it shows the site's, as the package expects."""

    model = Delivery
    fields = ("address", "shipped_on", "signed_by")
    readonly_fields = fields
    extra = 0

    # The admin shows a method's None as "None", so the method shows the empty value itself.
    @admin.display(description="Signed by")
    def signed_by(self, delivery):
        return self.get_empty_value_display()


# The inlines below are not listed by any admin. A test puts one in an admin's `inlines` when
# it needs that layout.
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


def shelf(line):
    return "A1"


shelf.short_description = "Shelf number"


class FunctionLineInline(admin.TabularInline):
    """Shows what a function returns. The admin names the function's cell after it, but not
    the heading of its column."""

    model = OrderLine
    fields = ("product", shelf, "quantity")
    readonly_fields = (shelf,)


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


# Inlines of a product, one for each foreign key that points at the product: the order lines
# through `OrderLine.product`, the bundles the product leads through `Bundle.lead`, and the
# bundles it replaces in through `Bundle.replacement`. A bundle has two foreign keys to the
# product, so each bundle inline sets `fk_name` to pick one. All three keys are hidden with "+",
# so they have no name on the product's side, and the admin posts the inlines under "-1", "-2"
# and "-3", in order. Two models are behind these empty names, so the name alone can't tell
# which model an inline edits.
class ProductLineInline(admin.TabularInline):
    model = OrderLine


class LeadBundleInline(admin.TabularInline):
    model = Bundle
    fk_name = "lead"


class ReplacementBundleInline(admin.TabularInline):
    model = Bundle
    fk_name = "replacement"


class AutocompleteLineInline(admin.TabularInline):
    """Picks the product in an autocomplete box, which the admin's script has to set up in each
    form it adds."""

    model = OrderLine
    autocomplete_fields = ("product",)


# An order with its lines in a table and its deliveries one under another, in that order. A
# closed order shows its deliveries through an inline its `inlines` does not list.
@admin.register(Order)
class OrderAdmin(admin.ModelAdmin):
    inlines = (OrderLineInline, DeliveryInline)

    def get_inlines(self, request, obj):
        if obj is not None and obj.closed:
            return OrderLineInline, ArchivedDeliveryInline
        return super().get_inlines(request, obj)


def _kept_forms(formset):
    """The forms of ``formset`` that will be saved: filled in, valid, and not marked
    for deletion."""
    return [
        form
        for form in formset.forms
        if form.has_changed() and form.is_valid() and not form.cleaned_data.get("DELETE")
    ]
