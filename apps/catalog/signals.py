import contextlib
import threading

from django.db.models.signals import post_save
from django.dispatch import receiver

from .models import SKU, Product, SellUnit

_state = threading.local()


class _Extra(threading.local):
    def __init__(self):
        self.ids = set()

    def pop(self):
        ids, self.ids = self.ids, set()
        return ids


_state_extra = _Extra()


@contextlib.contextmanager
def deferred_search_index():
    """Bulk imports: collect touched products and rebuild each search projection once at the end."""
    _state.pending = set()
    try:
        yield _state.pending
    finally:
        pending, _state.pending = _state.pending, None
        for p in Product.objects.filter(pk__in=pending).select_related("brand"):
            p.rebuild_search_text()
        from .projection import refresh
        refresh(pending | _state_extra.pop())


def _touch(product):
    pending = getattr(_state, "pending", None)
    if pending is not None:
        pending.add(product.pk)
    else:
        product.rebuild_search_text()


@receiver(post_save, sender=Product)
def _product_saved(sender, instance, **kw):
    _touch(instance)


@receiver(post_save, sender=SKU)
@receiver(post_save, sender=SellUnit)
def _sku_saved(sender, instance, **kw):
    _touch(instance.product if sender is SKU else instance.sku.product)


def _projection(product_id):
    from .projection import refresh_later
    if getattr(_state, "pending", None) is None:
        refresh_later(product_id)
    else:  # bulk imports refresh once at the end instead
        _state_extra.ids.add(product_id)


def _connect_projection_signals():
    from apps.inventory.models import StockLevel
    from apps.pricing.models import PriceListItem

    @receiver(post_save, sender=StockLevel, weak=False)
    def _stock_changed(sender, instance, **kw):
        _projection(instance.sku.product_id)

    @receiver(post_save, sender=PriceListItem, weak=False)
    def _price_changed(sender, instance, **kw):
        _projection(instance.sell_unit.sku.product_id)


_connect_projection_signals()
