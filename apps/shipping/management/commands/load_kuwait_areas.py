"""Add every Kuwait governorate/area as a delivery zone. Idempotent: existing zones (and their fees) are never changed."""
from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils.text import slugify

from apps.core.bootstrap import bootstrap
from apps.shipping.kuwait_areas import KUWAIT_AREAS
from apps.shipping.models import DeliveryZone


def load_kuwait_areas(company):
    created = 0
    with transaction.atomic():
        for gar, gen, areas in KUWAIT_AREAS:
            for aar, aen in areas:
                _, new = DeliveryZone.objects.get_or_create(company=company, code=slugify(f"{gen}-{aen}"), defaults={
                    "governorate_ar": gar, "governorate_en": gen, "area_ar": aar, "area_en": aen})
                created += new
    return created


class Command(BaseCommand):
    help = "Add all Kuwait governorates and areas as delivery zones (keeps existing zones and fees)"

    def handle(self, *args, **opts):
        n = load_kuwait_areas(bootstrap())
        self.stdout.write(f"kuwait areas: {n} added, {DeliveryZone.objects.count()} zones in total")
