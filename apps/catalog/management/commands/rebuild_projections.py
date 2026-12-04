from django.core.management.base import BaseCommand

from apps.catalog.models import Product
from apps.catalog.projection import refresh


class Command(BaseCommand):
    help = "Rebuild search text and listing projection (price_from / in_stock) for all products"

    def handle(self, *args, **opts):
        ids = list(Product.objects.values_list("pk", flat=True))
        for i in range(0, len(ids), 500):
            batch = ids[i:i + 500]
            for p in Product.objects.filter(pk__in=batch).select_related("brand"):
                p.rebuild_search_text()
            refresh(batch)
        self.stdout.write(f"rebuilt {len(ids)} products")
