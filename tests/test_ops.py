"""T48 (carrier outage), T51 (CMS schedule/rollback), worker loop, outbox retry/dead-letter."""
import datetime

import pytest
from django.utils import timezone

from apps.cms import services as cms
from apps.cms.models import Page
from apps.core.errors import BusinessError
from apps.core.management.commands.run_worker import HANDLERS, process_outbox, run_once
from apps.core.models import AuditEvent, OutboxEvent
from apps.core.services import enqueue
from apps.sales import services as sales
from apps.sales.models import Order
from apps.shipping.models import Shipment
from apps.shipping.services import SandboxCarrier
from tests.conftest import make_sku, stock
from tests.helpers import order, pay_order

pytestmark = pytest.mark.django_db


def test_T48_carrier_outage_falls_back_to_manual_on_same_shipment(w):
    sku = make_sku(w, "S1", unit_price="10.000")
    stock(w, sku, 10)
    o = order(w, [(sku.units["unit"].pk, 1)])
    pay_order(o)
    ships = sales.start_picking(w.u["warehouse_manager"], o)
    s = ships[0]
    sales.pack(w.u["warehouse_manager"], s)
    SandboxCarrier.outage = True
    try:
        sales.dispatch(w.u["warehouse_manager"], s, carrier=w.carrier)
        # retrying dispatch (e.g. operator double-click while the API is down) does not create anything new
        sales.dispatch(w.u["warehouse_manager"], s, carrier=w.carrier)
    finally:
        SandboxCarrier.outage = False
    s.refresh_from_db()
    assert s.status == "dispatched" and s.booked_via == "manual" and s.tracking_number.startswith("MAN-")
    assert Shipment.objects.filter(order=o).count() == 1
    assert AuditEvent.objects.filter(action="shipping.carrier.fallback", object_id=str(s.pk)).count() == 1
    sales.deliver(w.u["general_manager"], s, proof="signed")
    o.refresh_from_db()
    assert o.fulfillment_status == "delivered"


def test_T51_cms_banner_scheduled_per_language_and_rollback(w):
    page = Page.objects.update_or_create(company=w.company, slug="home", defaults=dict(kind="home", title_ar="الرئيسية", title_en="Home"))[0]
    ed = w.u["cms_editor"]
    v1 = cms.save_draft(ed, page, [{"type": "hero", "title_ar": "أهلاً", "title_en": "Welcome", "link": "/ar/"}])
    cms.publish(ed, v1)
    now = timezone.now()
    later = now + datetime.timedelta(hours=2)
    v2 = cms.save_draft(ed, page, [
        {"type": "hero", "title_ar": "أهلاً", "title_en": "Welcome", "link": "/ar/"},
        {"type": "promo_banner", "title_ar": "تخفيضات رمضان", "title_en": "Ramadan sale", "link": "/ar/c/cleaning/",
         "locales": ["ar"], "start": later.isoformat(), "end": (later + datetime.timedelta(days=1)).isoformat()}])
    cms.publish(ed, v2)
    assert [b["type"] for b in cms.visible_blocks(page, "ar", at=now)] == ["hero"]            # not yet
    assert [b["type"] for b in cms.visible_blocks(page, "ar", at=later)] == ["hero", "promo_banner"]  # on time, Arabic
    assert [b["type"] for b in cms.visible_blocks(page, "en", at=later)] == ["hero"]           # not in English
    assert [b["type"] for b in cms.visible_blocks(page, "ar", at=later + datetime.timedelta(days=2))] == ["hero"]  # expired
    cms.rollback(ed, page, 1)
    assert [b["type"] for b in cms.visible_blocks(page, "ar", at=later + datetime.timedelta(seconds=1))] == ["hero"]
    assert page.versions.count() == 3  # history kept
    # external links / scripts are refused
    with pytest.raises(BusinessError):
        cms.save_draft(ed, page, [{"type": "promo_banner", "title_ar": "x", "title_en": "x", "link": "https://evil.example"}])
    # marketing manager can edit but not publish
    v = cms.save_draft(w.u["marketing_manager"], page, [{"type": "hero", "title_ar": "ب", "title_en": "b", "link": "/en/"}])
    with pytest.raises(Exception):
        cms.publish(w.u["marketing_manager"], v)


def test_worker_expires_unpaid_orders_and_releases_stock(w):
    sku = make_sku(w, "W1", unit_price="10.000")
    stock(w, sku, 1)
    o = order(w, [(sku.units["unit"].pk, 1)])
    Order.objects.filter(pk=o.pk).update(created_at=timezone.now() - datetime.timedelta(hours=3))
    from apps.inventory.models import Reservation
    Reservation.objects.filter(order_line__order=o).update(expires_at=timezone.now() - datetime.timedelta(minutes=1))
    out = run_once()
    assert out["expire_unpaid"] != "error"
    o.refresh_from_db()
    assert o.status == "cancelled"
    from apps.inventory.services import available
    assert available(sku, w.wh) == 1
    run_once()  # second pass changes nothing
    assert available(sku, w.wh) == 1


def test_outbox_retry_then_dead_letter(w):
    calls = {"n": 0}

    def flaky(payload):
        calls["n"] += 1
        raise RuntimeError("provider down")

    HANDLERS["test.flaky"] = flaky
    try:
        ev = enqueue("test.flaky", {"x": 1}, dedupe_key="t-1")
        assert enqueue("test.flaky", {"x": 1}, dedupe_key="t-1").pk == ev.pk  # deduplicated
        ev.max_attempts = 2
        ev.save()
        process_outbox()
        ev.refresh_from_db()
        assert ev.status == "failed" and ev.next_attempt_at > timezone.now()
        OutboxEvent.objects.filter(pk=ev.pk).update(next_attempt_at=None)
        process_outbox()
        ev.refresh_from_db()
        assert ev.status == "dead" and calls["n"] == 2
    finally:
        HANDLERS.pop("test.flaky")
    ok = enqueue("notify.customer", {"order": "x"})
    process_outbox()
    ok.refresh_from_db()
    assert ok.status == "done"


def test_production_bootstrap_and_first_owner_only_once(monkeypatch):
    import io

    from django.core.management import CommandError, call_command

    from apps.core.models import AuditEvent, Company
    from apps.iam.authz import has_perm
    from apps.iam.models import User
    from apps.tax.models import TaxRule

    call_command("bootstrap_company", stdout=io.StringIO())
    call_command("bootstrap_company", stdout=io.StringIO())  # idempotent
    company = Company.objects.get(code="DAC")
    assert not TaxRule.objects.filter(company=company).exists()  # no tax switched on by bootstrap

    monkeypatch.setattr("sys.stdin", io.StringIO("short\n"))
    with pytest.raises(CommandError):  # password policy applies
        call_command("create_owner", "--username", "boss", "--password-stdin", stdout=io.StringIO())

    monkeypatch.setattr("sys.stdin", io.StringIO("A-Long-Owner-Passphrase-2026\n"))
    call_command("create_owner", "--username", "boss", "--password-stdin", stdout=io.StringIO())
    boss = User.objects.get(username="boss")
    assert boss.is_staff and not boss.is_superuser and not boss.mfa_enabled  # MFA enrolment forced at first sign-in
    assert has_perm(boss, "iam.role.assign", company=company)
    assert AuditEvent.objects.filter(action="iam.owner.bootstrap", object_id=str(boss.pk)).exists()

    monkeypatch.setattr("sys.stdin", io.StringIO("Another-Long-Passphrase-2026\n"))
    with pytest.raises(CommandError):  # a second "first owner" is refused
        call_command("create_owner", "--username", "boss2", "--password-stdin", stdout=io.StringIO())
