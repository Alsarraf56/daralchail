import datetime
import os
from decimal import Decimal

os.environ.setdefault("DAC_TESTING", "1")
os.environ.setdefault("DJANGO_DEBUG", "0")
os.environ.setdefault("MFA_REQUIRED_FOR_STAFF", "1")

import pytest
from django.utils import timezone

from apps.catalog.models import SKU, Category, Product, SellUnit
from apps.core.bootstrap import bootstrap
from apps.iam.models import Role, User, UserRole
from apps.inventory import services as inv
from apps.inventory.models import Location, Warehouse
from apps.pricing.models import PriceList, PriceListItem
from apps.purchasing.models import Supplier, SupplierProduct
from apps.shipping.models import Carrier, DeliveryZone
from apps.tax.models import TaxClass

ROLES = ["owner", "general_manager", "finance_manager", "accountant", "purchasing_manager", "purchasing_clerk",
         "warehouse_manager", "warehouse_picker", "sales_manager", "customer_support", "marketing_manager", "cms_editor",
         "delivery_agent", "external_auditor", "technical_admin", "catalog_manager"]


def make_user(company, username, role=None, staff=True, warehouse=None):
    u = User.objects.create_user(username=username, password="Test-Password-123!", company=company, is_staff=staff)
    if role:
        UserRole.objects.create(user=u, role=Role.objects.get(code=role), company=company, warehouse=warehouse)
    return u


class World:
    pass


def build_world():
    w = World()
    w.company = bootstrap()
    w.u = {r: make_user(w.company, r, r) for r in ROLES}
    w.u["owner2"] = make_user(w.company, "owner2", "owner")
    w.wh = Warehouse.objects.create(company=w.company, code="WH-A", name_ar="أ", name_en="A", priority=0)
    w.wh2 = Warehouse.objects.create(company=w.company, code="WH-B", name_ar="ب", name_en="B", priority=10)
    for wh in (w.wh, w.wh2):
        Location.objects.create(warehouse=wh, code="A-01", kind="sellable", is_default=True)
        Location.objects.create(warehouse=wh, code="QRN", kind="quarantine", is_default=True)
    w.cat = Category.objects.create(company=w.company, name_ar="نظافة", name_en="Cleaning", slug="cleaning")
    w.std = TaxClass.objects.get(company=w.company, code="STANDARD")
    w.general = PriceList.objects.create(company=w.company, name="General", kind="general",
                                         valid_from=timezone.now() - datetime.timedelta(days=1))
    w.supplier = Supplier.objects.create(company=w.company, code="SUP-1", name_ar="مورد", name_en="Supplier One")
    w.supplier2 = Supplier.objects.create(company=w.company, code="SUP-2", name_ar="مورد2", name_en="Supplier Two")
    w.zone = DeliveryZone.objects.create(company=w.company, code="hawalli-salmiya", governorate_ar="حولي", governorate_en="Hawalli",
                                         area_ar="السالمية", area_en="Salmiya")
    w.remote = DeliveryZone.objects.create(company=w.company, code="jahra", governorate_ar="الجهراء", governorate_en="Jahra",
                                           area_ar="الجهراء", area_en="Jahra", free_shipping_allowed=False, extra_fee=Decimal("0.500"))
    w.carrier = Carrier.objects.create(company=w.company, code="SBX", name="Sandbox", adapter="sandbox")
    return w


def make_sku(w, code, unit_price="1.000", pack=3, carton=12, pack_price=None, carton_price=None, cost="0.500",
             weight="0.5", track_expiry=False, status="active"):
    p = Product.objects.create(company=w.company, name_ar=f"منتج {code}", name_en=f"Product {code}", category=w.cat,
                               slug=code.lower(), status=status)
    sku = SKU.objects.create(company=w.company, product=p, code=code, tax_class=w.std, weight_kg=Decimal(weight),
                             track_expiry=track_expiry, track_lot=track_expiry)
    units = {"unit": SellUnit.objects.create(sku=sku, unit="unit", factor=1)}
    PriceListItem.objects.create(price_list=w.general, sell_unit=units["unit"], price=Decimal(unit_price))
    if pack:
        units["pack"] = SellUnit.objects.create(sku=sku, unit="pack", factor=pack)
        PriceListItem.objects.create(price_list=w.general, sell_unit=units["pack"], price=Decimal(pack_price or unit_price) * (pack if not pack_price else 1))
    if carton:
        units["carton"] = SellUnit.objects.create(sku=sku, unit="carton", factor=carton)
        PriceListItem.objects.create(price_list=w.general, sell_unit=units["carton"],
                                     price=Decimal(carton_price or unit_price) * (carton if not carton_price else 1))
    SupplierProduct.objects.create(supplier=w.supplier, sku=sku, unit_cost=Decimal(cost), valid_from=timezone.localdate(), is_default=True)
    sku.units = units
    return sku


def stock(w, sku, qty, cost="0.500", wh=None, lot="", expiry=None):
    """Opening stock through the real maker/checker adjustment path."""
    wh = wh or w.wh
    adj = inv.create_adjustment(w.u["warehouse_manager"], w.company, wh, "opening",
                                [{"sku": sku, "qty": qty, "unit_cost": Decimal(cost), "lot": lot, "expiry": expiry}],
                                perm="inventory.import.run")
    inv.approve_adjustment(w.u["finance_manager"], adj)
    return adj


ADDRESS = {"country": "KW", "block": "5", "street": "Salem Al-Mubarak", "building": "12", "floor": "2", "apartment": "4"}
CONTACT = {"name": "Test Customer", "phone": "+96550000000", "email": "customer@example.invalid"}


@pytest.fixture
def w(db):
    return build_world()


@pytest.fixture(autouse=True)
def _fresh_cache():
    """Rate-limit counters live in the cache: start every test with an empty one."""
    from django.core.cache import cache
    cache.clear()


@pytest.fixture(autouse=True)
def _run_on_commit_hooks(monkeypatch):
    """Tests run inside a transaction that never commits: run the listing-projection hook immediately instead."""
    from apps.catalog import projection
    monkeypatch.setattr(projection.transaction, "on_commit", lambda fn, *a, **k: fn())


@pytest.fixture
def shop(w):
    sku = make_sku(w, "DET-1", unit_price="2.500", cost="1.100")
    p = sku.product
    p.name_ar, p.name_en, p.slug = "منظف أرضيات بالليمون", "Lemon floor cleaner", "lemon-floor-cleaner"
    p.save()
    stock(w, sku, 50, cost="1.100")
    import datetime

    from apps.cms import services as cms
    from apps.cms.models import Page
    from apps.shipping.models import SlotTemplate
    for wd in range(7):
        SlotTemplate.objects.create(company=w.company, weekday=wd, start=datetime.time(16), end=datetime.time(20), capacity=20, cutoff_hours=0)
    page = Page.objects.update_or_create(company=w.company, slug="home", defaults=dict(kind="home", title_ar="الرئيسية", title_en="Home"))[0]
    v = cms.save_draft(w.u["cms_editor"], page, [{"type": "hero", "title_ar": "ماجلة بيتك بسعر أوفر", "title_en": "Your home essentials, for less",
                                                  "link": "/c/cleaning/"}, {"type": "category_grid"},
                                                 {"type": "product_carousel", "source": "new", "title_ar": "جديد", "title_en": "New", "limit": 8}])
    cms.publish(w.u["cms_editor"], v)
    terms = Page.objects.update_or_create(company=w.company, slug="terms", defaults=dict(kind="legal", title_ar="شروط البيع", title_en="Terms", show_in_footer=True))[0]
    cms.publish(w.u["cms_editor"], cms.save_draft(w.u["cms_editor"], terms, [{"type": "text", "text_ar": "نص", "text_en": "text"}]))
    w.sku = sku
    return w
