from django.conf import settings
from django.db import models
from django.db.models import Q

U = settings.AUTH_USER_MODEL


class DeliveryZone(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    code = models.CharField(max_length=80)
    governorate_ar = models.CharField(max_length=60)
    governorate_en = models.CharField(max_length=60)
    area_ar = models.CharField(max_length=80)
    area_en = models.CharField(max_length=80)
    extra_fee = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    free_shipping_allowed = models.BooleanField(default=True)
    active = models.BooleanField(default=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_zone")]
        ordering = ["governorate_en", "area_en"]

    def __str__(self):
        return f"{self.governorate_en} / {self.area_en}"


class SlotTemplate(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    weekday = models.PositiveSmallIntegerField()  # 0=Mon .. 6=Sun
    start = models.TimeField()
    end = models.TimeField()
    capacity = models.PositiveIntegerField(default=20)
    cutoff_hours = models.PositiveSmallIntegerField(default=3)
    active = models.BooleanField(default=True)


class Holiday(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    date = models.DateField()
    name = models.CharField(max_length=100)


class SlotBooking(models.Model):
    template = models.ForeignKey(SlotTemplate, on_delete=models.PROTECT)
    date = models.DateField()
    booked = models.PositiveIntegerField(default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["template", "date"], name="uniq_slot_booking")]


class Carrier(models.Model):
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    code = models.CharField(max_length=30)
    name = models.CharField(max_length=100)
    adapter = models.CharField(max_length=20, default="manual")  # manual | sandbox
    active = models.BooleanField(default=True)
    priority = models.IntegerField(default=100)
    cost_per_shipment = models.DecimalField(max_digits=10, decimal_places=3, default=0)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["company", "code"], name="uniq_carrier")]

    def __str__(self):
        return self.name


class Shipment(models.Model):
    STATUS = [(s, s) for s in ("pending", "picking", "packed", "dispatched", "delivered", "failed", "returned", "cancelled")]
    company = models.ForeignKey("core.Company", on_delete=models.PROTECT)
    number = models.CharField(max_length=30)
    order = models.ForeignKey("sales.Order", on_delete=models.PROTECT, related_name="shipments")
    warehouse = models.ForeignKey("inventory.Warehouse", on_delete=models.PROTECT)
    carrier = models.ForeignKey(Carrier, on_delete=models.PROTECT, null=True, blank=True)
    booked_via = models.CharField(max_length=20, blank=True)  # adapter actually used (manual fallback)
    agent = models.ForeignKey(U, on_delete=models.PROTECT, null=True, blank=True, related_name="+")
    status = models.CharField(max_length=12, choices=STATUS, default="pending", db_index=True)
    tracking_number = models.CharField(max_length=60, blank=True)
    cartons = models.PositiveSmallIntegerField(default=1)
    weight_kg = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    cost_actual = models.DecimalField(max_digits=10, decimal_places=3, default=0)
    attempts = models.PositiveSmallIntegerField(default=0)
    failure_reason = models.CharField(max_length=200, blank=True)
    proof_of_delivery = models.CharField(max_length=200, blank=True)
    delivered_at = models.DateTimeField(null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["order", "warehouse"], condition=~Q(status="cancelled"),
                                               name="uniq_active_shipment_per_wh")]


class ShipmentLine(models.Model):
    shipment = models.ForeignKey(Shipment, on_delete=models.PROTECT, related_name="lines")
    order_line = models.ForeignKey("sales.OrderLine", on_delete=models.PROTECT, related_name="shipment_lines")
    qty_base = models.PositiveBigIntegerField()
    reservation = models.ForeignKey("inventory.Reservation", on_delete=models.PROTECT, null=True, blank=True)
    allocations = models.JSONField(default=list, blank=True)  # [{lot_id, qty}] staged at dispatch


class CarrierEvent(models.Model):
    """Inbound carrier webhook inbox: unique event id → processed once."""

    carrier = models.ForeignKey(Carrier, on_delete=models.PROTECT)
    event_id = models.CharField(max_length=100)
    payload = models.JSONField()
    processed = models.BooleanField(default=False)
    received_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        constraints = [models.UniqueConstraint(fields=["carrier", "event_id"], name="uniq_carrier_event")]
