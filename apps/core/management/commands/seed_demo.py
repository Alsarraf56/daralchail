"""Seed DEMO data for development/staging. Refuses to run when DAC_ENVIRONMENT=production.

Demo staff passwords are random and written ONLY to .demo_credentials (mode 600, git-ignored).
"""
import datetime
import json
import os
import secrets
from decimal import ROUND_CEILING, Decimal

from django.conf import settings
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction
from django.utils import timezone
from django.utils.text import slugify

from apps.catalog.models import SKU, Barcode, Brand, Category, Product, ProductMedia, SellUnit
from apps.cms.models import Page
from apps.cms.services import publish, save_draft
from apps.core.bootstrap import bootstrap
from apps.core.demo_data import BRANDS, CATALOG, DEMO_USERS, LEGAL_PAGES, REMOTE_EXTRA, SCENTS, ZONES
from apps.iam.models import Role, User, UserRole
from apps.inventory import services as inv
from apps.inventory.models import Location, Warehouse
from apps.pricing.models import Coupon, PriceList, PriceListItem
from apps.purchasing.models import Supplier, SupplierProduct
from apps.shipping.models import Carrier, DeliveryZone, SlotTemplate
from apps.tax.models import TaxClass


def ean13(n):
    base = f"628{n:09d}"
    s = sum(int(d) * (3 if i % 2 else 1) for i, d in enumerate(base))
    return base + str((10 - s % 10) % 10)


def price_up(value, step=Decimal("0.005")):
    return (value / step).to_integral_value(rounding=ROUND_CEILING) * step


class _Deactivate(dict):
    """Dict of seed actors; deactivates them once the opening stock has been posted (see _opening_stock)."""


class Command(BaseCommand):
    help = "Load demo catalog, stock, users and content (NOT for production)"

    def add_arguments(self, parser):
        parser.add_argument("--no-users", action="store_true")
        parser.add_argument("--extra-skus", type=int, default=0, help="Generate N extra synthetic SKUs (load tests)")
        parser.add_argument("--stock-only", action="store_true",
                            help="Only add the demo opening stock (when the demo catalogue exists but has no stock at all)")

    def handle(self, *args, **opts):
        if settings.DAC["ENVIRONMENT"] == "production":
            raise CommandError("seed_demo is disabled in production")
        company = bootstrap()
        if opts["stock_only"]:
            with transaction.atomic():
                whs = [Warehouse.objects.get(company=company, code=c) for c in ("WH-MAIN", "WH-2")]
                skus = []
                for sku in SKU.objects.filter(company=company).order_by("id"):
                    sp = SupplierProduct.objects.filter(sku=sku, is_default=True).first()
                    units = {u.unit: u.factor for u in sku.sell_units.all()}
                    skus.append((sku, sp.unit_cost if sp else Decimal("0.100"), units.get("pack", 1), units.get("carton", 12)))
                self._opening_stock(company, whs, skus, self._seed_actors(company))
            self.stdout.write(self.style.SUCCESS("demo opening stock added"))
            return
        creds = {}
        with transaction.atomic():
            users = self._users(company, creds) if not opts["no_users"] else {}
            whs = self._warehouses(company)
            supplier = self._suppliers(company)
            general = PriceList.objects.get_or_create(company=company, name="General retail", kind="general",
                                                      defaults={"valid_from": timezone.now() - datetime.timedelta(days=1), "priority": 100})[0]
            PriceList.objects.get_or_create(company=company, name="Wholesale segment", kind="segment", segment="wholesale",
                                            defaults={"valid_from": timezone.now() - datetime.timedelta(days=1), "priority": 50})
            skus = self._catalog(company, general, supplier, opts["extra_skus"])
            self._zones_slots_carriers(company)
            self._cms(company, users.get("editor") or users.get("owner"))
            Coupon.objects.get_or_create(company=company, code="WELCOME10", defaults={
                "kind": "percent", "value": Decimal("10"), "min_basket": Decimal("10"), "first_order_only": True,
                "max_uses": 500, "valid_from": timezone.now() - datetime.timedelta(days=1), "priority": 10})
            Coupon.objects.get_or_create(company=company, code="FREESHIP", defaults={
                "kind": "free_shipping", "value": 0, "min_basket": Decimal("10"), "stackable": True, "max_uses": 200,
                "valid_from": timezone.now() - datetime.timedelta(days=1), "priority": 50})
        if not users:  # Render staging runs --no-users: stock still needs a maker and a checker
            with transaction.atomic():
                self._opening_stock(company, whs, skus, self._seed_actors(company))
        if users:
            self._opening_stock(company, whs, skus, users)
            path = os.path.join(settings.BASE_DIR, ".demo_credentials")
            with open(path, "w", encoding="utf-8") as fh:
                json.dump(creds, fh, indent=2)
            os.chmod(path, 0o600)
            self.stdout.write(self.style.WARNING(f"Demo staff passwords written to {path} (mode 600). Do not commit or share."))
        self.stdout.write(self.style.SUCCESS(f"Seeded {SKU.objects.filter(company=company).count()} SKUs"))

    def _seed_actors(self, company):
        """Two system accounts that only post the demo opening stock (maker != checker), then are deactivated.
        They have no usable password and are not staff, so nobody can sign in with them."""
        out = {}
        for username, role, key in (("system-demo-stock-maker", "warehouse_manager", "warehouse"),
                                    ("system-demo-stock-checker", "finance_manager", "finance")):
            u, _ = User.objects.get_or_create(username=username, defaults={"company": company, "is_staff": False})
            u.set_unusable_password()
            u.is_active = True
            u.save()
            UserRole.objects.get_or_create(user=u, role=Role.objects.get(code=role), company=company, warehouse=None)
            out[key] = u
        return _Deactivate(out)

    def _users(self, company, creds):
        out = {}
        for username, role in DEMO_USERS:
            u, created = User.objects.get_or_create(username=username, defaults={"company": company, "is_staff": True,
                                                                                 "email": f"{username}@example.invalid"})
            if created:
                pw = secrets.token_urlsafe(14)
                u.set_password(pw)
                u.save()
                creds[username] = {"password": pw, "role": role}
            UserRole.objects.get_or_create(user=u, role=Role.objects.get(code=role), company=company, warehouse=None)
            out[username] = u
        return out

    def _warehouses(self, company):
        out = []
        for code, ar, en, prio in (("WH-MAIN", "المخزن الرئيسي", "Main warehouse", 0), ("WH-2", "المخزن الثاني", "Second warehouse", 10)):
            wh, _ = Warehouse.objects.get_or_create(company=company, code=code, defaults={"name_ar": ar, "name_en": en, "priority": prio})
            for lcode, kind, default in (("A-01", "sellable", True), ("RCV", "receiving", True), ("QRN", "quarantine", True),
                                         ("DMG", "damaged", True)):
                Location.objects.get_or_create(warehouse=wh, code=lcode, defaults={"kind": kind, "is_default": default, "aisle": "A"})
            out.append(wh)
        return out

    def _suppliers(self, company):
        s, _ = Supplier.objects.get_or_create(company=company, code="SUP-001", defaults={
            "name_ar": "مورد تجريبي للمواد الاستهلاكية", "name_en": "Demo Consumables Supplier", "payment_terms_days": 30,
            "lead_time_days": 2})
        Supplier.objects.get_or_create(company=company, code="SUP-002", defaults={
            "name_ar": "مورد تجريبي للورقيات", "name_en": "Demo Paper Supplier", "payment_terms_days": 60})
        return s

    def _catalog(self, company, general, supplier, extra):
        std = TaxClass.objects.get(company=company, code="STANDARD")
        brands = [Brand.objects.get_or_create(company=company, name_en=en, defaults={"name_ar": ar, "made_in_kuwait": kw})[0]
                  for ar, en, kw in BRANDS]
        n, skus = 0, []
        for ci, (slug, ar, en, target, subs) in enumerate(CATALOG):
            top, _ = Category.objects.get_or_create(company=company, slug=slug, defaults={"name_ar": ar, "name_en": en, "sort": ci,
                                                                                         "target_sku_count": target})
            for si, (sar, sen, items) in enumerate(subs):
                sub, _ = Category.objects.get_or_create(company=company, slug=f"{slug}-{slugify(sen)}",
                                                        defaults={"name_ar": sar, "name_en": sen, "parent": top, "sort": si})
                for ii, (iar, ien, content, cost, pack, carton, weight, expiry) in enumerate(items):
                    for bi, brand in enumerate(brands[:2] if ci % 2 == 0 else brands[2:]):
                        n += 1
                        pslug = slugify(f"{ien}-{brand.name_en}")
                        product, _ = Product.objects.get_or_create(company=company, slug=pslug, defaults={
                            "name_ar": f"{iar} {brand.name_ar}", "name_en": f"{brand.name_en} {ien}", "category": sub, "brand": brand,
                            "short_desc_ar": content, "short_desc_en": content, "status": "active",
                            "desc_ar": f"{iar} من {brand.name_ar}. منتج تجريبي لأغراض الاختبار.",
                            "desc_en": f"{ien} by {brand.name_en}. Demo product for testing.",
                            "origin_country": "KW" if brand.made_in_kuwait else "AE",
                            "warnings_ar": "يحفظ بعيداً عن متناول الأطفال" if slug in ("home-cleaning", "laundry") else "",
                            "warnings_en": "Keep out of reach of children" if slug in ("home-cleaning", "laundry") else ""})
                        art = f"/static/img/p/{slugify(ien)}-{brand.name_en.lower()}.svg"  # demo illustration (scripts/gen_product_art.py)
                        if not product.media.exists():
                            ProductMedia.objects.create(product=product, image_url=art, alt_ar=product.name_ar, alt_en=product.name_en)
                        else:  # databases seeded before per-product art existed still point at the category icon
                            product.media.filter(image_url__startswith="/static/img/cat-").update(image_url=art)
                        variants = SCENTS[:2] if slug in ("home-cleaning", "laundry") and ii == 0 else SCENTS[:1]
                        for vi, (var_ar, var_en) in enumerate(variants):
                            code = f"DAC-{ci+1:02d}{si+1:02d}{ii+1:02d}{bi+1}{vi}"
                            c = Decimal(cost) * (Decimal("1.00") + Decimal(bi) / 20)
                            sku, created = SKU.objects.get_or_create(company=company, code=code, defaults={
                                "product": product, "tax_class": std, "variant_label_ar": var_ar, "variant_label_en": var_en,
                                "content_label": content, "weight_kg": Decimal(weight), "track_expiry": expiry, "track_lot": expiry,
                                "reorder_point": carton * 2, "safety_stock": pack})
                            skus.append((sku, c, pack, carton))
                            if created:
                                self._units_prices(company, sku, c, pack, carton, general, supplier, len(skus))
        for k in range(extra):
            cat = Category.objects.filter(company=company, parent__isnull=False).order_by("id")[k % 20]
            product = Product.objects.create(company=company, slug=f"synthetic-{k}", name_ar=f"منتج تجريبي {k}",
                                             name_en=f"Synthetic product {k}", category=cat, status="active")
            sku = SKU.objects.create(company=company, product=product, code=f"SYN-{k:06d}", tax_class=std, weight_kg=Decimal("0.5"))
            self._units_prices(company, sku, Decimal("0.400"), 3, 12, general, supplier, 100000 + k)
        return skus

    def _units_prices(self, company, sku, cost, pack, carton, general, supplier, n):
        unit_price = price_up(cost / Decimal("0.70"))
        for unit, factor, price in (("unit", 1, unit_price), ("pack", pack, price_up(unit_price * pack * Decimal("0.97"))),
                                    ("carton", carton, price_up(unit_price * carton * Decimal("0.92")))):
            if unit == "pack" and pack <= 1:
                continue
            bc = ean13(n * 10 + factor % 10 + (1 if unit == "pack" else 2 if unit == "carton" else 0))
            su = SellUnit.objects.create(sku=sku, unit=unit, factor=factor, barcode=bc)
            if not Barcode.objects.filter(company=company, code=bc).exists():
                Barcode.objects.create(company=company, code=bc, sell_unit=su)
            PriceListItem.objects.create(price_list=general, sell_unit=su, price=price)
        SupplierProduct.objects.create(supplier=supplier, sku=sku, unit_cost=cost, valid_from=timezone.localdate(), is_default=True,
                                       moq=carton, purchase_unit_factor=carton)

    def _opening_stock(self, company, whs, skus, users):
        if inv.StockMove.objects.filter(company=company).exists():  # never touch real or existing stock
            self._retire(users)
            return
        lines_main, lines_2 = [], []
        expiry = timezone.localdate() + datetime.timedelta(days=365)
        for i, (sku, cost, pack, carton) in enumerate(skus):
            qty = carton * (8 if i % 7 else 1)
            lot = f"OPEN-{sku.code}" if (sku.track_lot or sku.track_expiry) else ""
            lines_main.append({"sku": sku, "qty": qty, "unit_cost": cost, "lot": lot, "expiry": expiry if lot else None})
            if i % 3 == 0:
                lines_2.append({"sku": sku, "qty": carton * 2, "unit_cost": cost, "lot": lot, "expiry": expiry if lot else None})
        for wh, lines in ((whs[0], lines_main), (whs[1], lines_2)):
            adj = inv.create_adjustment(users["warehouse"], company, wh, "opening", lines, reason="Demo opening stock",
                                        perm="inventory.import.run")
            inv.approve_adjustment(users["finance"], adj)
        self._retire(users)

    @staticmethod
    def _retire(users):
        if isinstance(users, _Deactivate):
            for u in users.values():
                u.is_active = False
                u.save(update_fields=["is_active"])

    def _zones_slots_carriers(self, company):
        for gar, gen, areas in ZONES:
            for aar, aen in areas:
                DeliveryZone.objects.get_or_create(company=company, code=slugify(f"{gen}-{aen}"), defaults={
                    "governorate_ar": gar, "governorate_en": gen, "area_ar": aar, "area_en": aen,
                    "extra_fee": Decimal(REMOTE_EXTRA.get(aen, "0")), "free_shipping_allowed": aen not in REMOTE_EXTRA})
        if not SlotTemplate.objects.filter(company=company).exists():
            for wd in range(7):
                if wd == 4:  # Friday: no delivery by default (editable)
                    continue
                for start, end in ((datetime.time(10), datetime.time(14)), (datetime.time(16), datetime.time(21))):
                    SlotTemplate.objects.create(company=company, weekday=wd, start=start, end=end, capacity=40)
        Carrier.objects.get_or_create(company=company, code="OWN", defaults={"name": "Own driver (manual)", "adapter": "manual",
                                                                             "cost_per_shipment": Decimal("1.500")})
        Carrier.objects.get_or_create(company=company, code="SBX", defaults={"name": "Sandbox courier API", "adapter": "sandbox",
                                                                             "cost_per_shipment": Decimal("1.250"), "priority": 50})

    def _cms(self, company, editor):
        home, _ = Page.objects.get_or_create(company=company, slug="home", defaults={"kind": "home", "title_ar": "الرئيسية", "title_en": "Home"})
        if editor and not home.versions.exists():
            blocks = [
                {"type": "promo_strip", "text_ar": "توصيل مجاني للطلبات فوق 30 د.ك داخل المناطق المؤهلة",
                 "text_en": "Free delivery over 30 KWD in eligible areas"},
                {"type": "hero", "title_ar": "ماجلة بيتك بسعر أوفر", "title_en": "Your home essentials, for less",
                 "subtitle_ar": "أساسيات كل بيت — بالحبة والباكيت والكرتون", "subtitle_en": "Every home's essentials — by piece, pack or carton",
                 "cta_ar": "تسوق الآن", "cta_en": "Shop now", "link": "/c/home-cleaning/", "image": "/static/img/hero.svg"},
                {"type": "quick_links", "items": [
                    {"title_ar": "عروض اليوم", "title_en": "Today's offers", "link": "/offers/"},
                    {"title_ar": "الجملة والكراتين", "title_en": "Wholesale & cartons", "link": "/search/?unit=carton"},
                    {"title_ar": "باقات الشهر", "title_en": "Monthly bundles", "link": "/bundles/"},
                    {"title_ar": "صنع في الكويت", "title_en": "Made in Kuwait", "link": "/search/?made_in_kuwait=1"},
                    {"title_ar": "أقل من دينار", "title_en": "Under 1 KWD", "link": "/search/?max_price=1"},
                    {"title_ar": "تصفية المخزون", "title_en": "Clearance", "link": "/offers/?clearance=1"}]},
                {"type": "category_grid"},
                {"type": "product_carousel", "source": "bestsellers", "title_ar": "الأكثر مبيعاً", "title_en": "Best sellers", "limit": 8},
                {"type": "product_carousel", "source": "new", "title_ar": "وصل حديثاً", "title_en": "New arrivals", "limit": 8},
                {"type": "info_strip", "items": [
                    {"title_ar": "توصيل في نفس اليوم أو اليوم التالي", "title_en": "Same-day or next-day delivery"},
                    {"title_ar": "الدفع بالكي نت والبطاقات (تجريبي)", "title_en": "KNET & cards (sandbox)"},
                    {"title_ar": "إرجاع وفق السياسة المعتمدة", "title_en": "Returns per the approved policy"}]},
            ]
            v = save_draft(editor, home, blocks, "initial demo homepage")
            publish(editor, v)
        for slug, ar, en in LEGAL_PAGES:
            p, created = Page.objects.get_or_create(company=company, slug=slug, defaults={"kind": "legal", "title_ar": ar, "title_en": en,
                                                                                        "show_in_footer": True})
            if created and editor:
                v = save_draft(editor, p, [{"type": "text",
                                            "text_ar": "هذه الصفحة بانتظار صياغة واعتماد النص القانوني من المالك والمختص. لا تُنشر قبل الاعتماد.",
                                            "text_en": "This page awaits legal drafting and approval by the owner and a qualified advisor. Not for publication before approval."}])
                publish(editor, v)
