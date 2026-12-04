"""Listing projection: Product.price_from / Product.in_stock. Refreshed after commit when prices or stock change,
and fully rebuilt by `manage.py rebuild_projections` (also safe to run any time)."""
from django.db import transaction
from django.utils import timezone

from .models import Product


def refresh(product_ids):
    from apps.inventory.services import available_all
    from apps.pricing.models import PriceListItem
    now = timezone.now()
    for p in Product.objects.filter(pk__in=list(product_ids)).prefetch_related("skus__sell_units"):
        price, stock = None, False
        for sku in p.skus.all():
            if not sku.active:
                continue
            units = sorted((u for u in sku.sell_units.all() if u.sellable), key=lambda u: u.factor)
            if units:
                item = (PriceListItem.objects.filter(sell_unit=units[0], price_list__kind="general", price_list__active=True,
                                                     price_list__valid_from__lte=now, min_qty__lte=units[0].min_qty)
                        .exclude(price_list__valid_to__lt=now).order_by("price_list__priority", "-min_qty").first())
                if item is not None and (price is None or item.price < price):
                    price = item.price
            stock = stock or available_all(sku) > 0
        if p.price_from != price or p.in_stock != stock:
            Product.objects.filter(pk=p.pk).update(price_from=price, in_stock=stock)


def refresh_later(product_id):
    """Run after the surrounding transaction commits (discarded automatically on rollback)."""
    transaction.on_commit(lambda: refresh([product_id]))
