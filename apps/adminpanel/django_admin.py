"""Django admin for MASTER DATA only, with permissions taken from the RBAC registry (not Django model perms).
Transactional records (orders, stock moves, journals, audit, payments) are deliberately NOT editable here: they change
only through the audited domain services in /admin-panel/ and the API."""
from django.contrib import admin

from apps.catalog.models import Brand, Category, Product, ProductMedia, SellUnit, SKU
from apps.inventory.models import Location, Warehouse
from apps.ledger.models import Account
from apps.pricing.models import Coupon, PriceList
from apps.purchasing.models import Supplier
from apps.shipping.models import Carrier, DeliveryZone, Holiday, SlotTemplate
from apps.tax.models import TaxClass
from apps.iam.authz import has_perm
from apps.core.services import audit


class RBACAdmin(admin.ModelAdmin):
    view_perm = None
    edit_perm = None
    company_field = "company"

    def _ok(self, request, perm):
        u = request.user
        return bool(perm and u.is_active and u.is_staff and has_perm(u, perm, company=u.company))

    def has_module_permission(self, request):
        return self._ok(request, self.view_perm)

    def has_view_permission(self, request, obj=None):
        return self._ok(request, self.view_perm)

    def has_add_permission(self, request):
        return self._ok(request, self.edit_perm)

    def has_change_permission(self, request, obj=None):
        return self._ok(request, self.edit_perm)

    def has_delete_permission(self, request, obj=None):
        return False  # master data is archived/deactivated, never deleted

    def get_queryset(self, request):
        qs = super().get_queryset(request)
        return qs.filter(**{self.company_field: request.user.company}) if self.company_field else qs

    def save_model(self, request, obj, form, change):
        if self.company_field == "company" and not change:
            obj.company = request.user.company
        before = {f: str(form.initial.get(f)) for f in form.changed_data} if change else None
        super().save_model(request, obj, form, change)
        audit(f"admin.{obj._meta.model_name}.{'change' if change else 'add'}", obj._meta.model_name, obj.pk, actor=request.user,
              company=request.user.company, before=before, after={f: str(form.cleaned_data.get(f)) for f in form.changed_data})

    def get_exclude(self, request, obj=None):
        return ("company",) if self.company_field == "company" else ()


class RBACInline:
    """Inlines follow the same RBAC as their parent; Django model permissions are not used (non-superuser staff
    would otherwise never see product images or sell units)."""
    view_perm, edit_perm = "catalog.product.view", "catalog.product.edit"

    def _ok(self, request, perm):
        u = request.user
        return bool(u.is_active and u.is_staff and has_perm(u, perm, company=u.company))

    def has_view_permission(self, request, obj=None):
        return self._ok(request, self.view_perm)

    def has_add_permission(self, request, obj=None):
        return self._ok(request, self.edit_perm)

    def has_change_permission(self, request, obj=None):
        return self._ok(request, self.edit_perm)


class SellUnitInline(RBACInline, admin.TabularInline):
    model = SellUnit
    extra = 0
    fields = ("unit", "factor", "barcode", "barcode_type", "sellable", "purchasable", "min_qty", "max_qty")

    def get_readonly_fields(self, request, obj=None):
        return ("factor",) if obj is not None and obj.stockmove_set.exists() else ()  # PRD-01 factor lock

    def has_delete_permission(self, request, obj=None):
        return False


class MediaInline(RBACInline, admin.TabularInline):
    model = ProductMedia
    extra = 1
    fields = ("image", "alt_ar", "alt_en", "sort", "licensed")

    def has_delete_permission(self, request, obj=None):
        return self._ok(request, self.edit_perm)


@admin.register(Category)
class CategoryAdmin(RBACAdmin):
    view_perm, edit_perm = "catalog.product.view", "catalog.product.edit"
    list_display = ("name_ar", "name_en", "slug", "parent", "active", "restricted")
    search_fields = ("name_ar", "name_en", "slug")


@admin.register(Brand)
class BrandAdmin(RBACAdmin):
    view_perm, edit_perm = "catalog.product.view", "catalog.product.edit"
    list_display = ("name_ar", "name_en", "origin_country", "made_in_kuwait")


@admin.register(Product)
class ProductAdmin(RBACAdmin):
    view_perm, edit_perm = "catalog.product.view", "catalog.product.edit"
    list_display = ("name_ar", "name_en", "category", "brand", "status")
    list_filter = ("status", "category")
    search_fields = ("name_ar", "name_en", "search_text")
    inlines = [MediaInline]
    readonly_fields = ("version",)

    def get_readonly_fields(self, request, obj=None):
        ro = ["version"]
        if not has_perm(request.user, "catalog.product.publish", company=request.user.company):
            ro.append("status")
        return ro


@admin.register(SKU)
class SKUAdmin(RBACAdmin):
    view_perm, edit_perm = "catalog.product.view", "catalog.product.edit"
    list_display = ("code", "product", "tax_class", "reorder_point", "active")
    search_fields = ("code", "product__name_ar", "product__name_en")
    inlines = [SellUnitInline]

    def get_readonly_fields(self, request, obj=None):
        ro = []
        if not has_perm(request.user, "tax.rule.propose", company=request.user.company):
            ro.append("tax_class")
        if not has_perm(request.user, "field.margin.view", company=request.user.company):
            ro.append("min_margin")
        return ro


@admin.register(Supplier)
class SupplierAdmin(RBACAdmin):
    view_perm, edit_perm = "purchasing.supplier.view", "purchasing.supplier.edit"
    search_fields = ("code", "name_ar", "name_en")
    list_display = ("code", "name_ar", "name_en")


@admin.register(Warehouse)
class WarehouseAdmin(RBACAdmin):
    view_perm, edit_perm = "inventory.stock.view", "settings.manage"
    list_display = ("code", "name_ar", "name_en", "priority")


@admin.register(Location)
class LocationAdmin(RBACAdmin):
    view_perm, edit_perm, company_field = "inventory.stock.view", "settings.manage", "warehouse__company"
    list_display = ("warehouse", "code", "kind", "is_default")


@admin.register(DeliveryZone)
class ZoneAdmin(RBACAdmin):
    view_perm, edit_perm = "shipping.manage", "shipping.manage"
    list_display = ("governorate_ar", "area_ar", "area_en", "extra_fee", "free_shipping_allowed", "active")
    list_editable = ("extra_fee", "free_shipping_allowed", "active")
    list_filter = ("governorate_en", "active", "free_shipping_allowed")
    search_fields = ("code", "area_ar", "area_en")
    list_per_page = 200


@admin.register(SlotTemplate)
class SlotAdmin(RBACAdmin):
    view_perm, edit_perm = "shipping.manage", "shipping.manage"
    list_display = ("weekday", "start", "end", "capacity", "cutoff_hours", "active")


@admin.register(Holiday)
class HolidayAdmin(RBACAdmin):
    view_perm, edit_perm = "shipping.manage", "shipping.manage"


@admin.register(Carrier)
class CarrierAdmin(RBACAdmin):
    view_perm, edit_perm = "shipping.manage", "shipping.manage"


@admin.register(PriceList)
class PriceListAdmin(RBACAdmin):
    """Price list headers only; prices change through pricing.set_price (margin policy) in /admin-panel/new/price/."""
    view_perm, edit_perm = "pricing.price.view", "pricing.price.edit"
    list_display = ("name", "kind", "priority", "active", "valid_from", "valid_to")


@admin.register(Coupon)
class CouponAdmin(RBACAdmin):
    view_perm, edit_perm = "pricing.coupon.manage", "pricing.coupon.manage"
    list_display = ("code", "kind", "value")


@admin.register(TaxClass)
class TaxClassAdmin(RBACAdmin):
    """Read-only: rates live in TaxRule and change only through propose/approve."""
    view_perm, edit_perm = "tax.rule.view", None


@admin.register(Account)
class AccountAdmin(RBACAdmin):
    view_perm, edit_perm = "ledger.view", "ledger.account.manage"
    list_display = ("code", "name_ar", "name_en", "type", "is_group")
    search_fields = ("code", "name_ar", "name_en")


admin.site.site_header = "Dar Al Chail — master data"
admin.site.site_title = "Dar Al Chail"
