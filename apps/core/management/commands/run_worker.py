"""Background worker (ARC-02/NFR): outbox delivery, reservation and unpaid-order expiry, payment reconciliation,
webhook/refund retries and queued imports. Run one or more instances; every task is idempotent and uses row locks.

    python manage.py run_worker            # loop forever
    python manage.py run_worker --once     # one pass (cron / tests)
"""
import datetime
import logging
import time

from django.core.management.base import BaseCommand
from django.db import transaction
from django.utils import timezone

log = logging.getLogger("dac.worker")

HANDLERS = {}


def handler(topic):
    def deco(fn):
        HANDLERS[topic] = fn
        return fn
    return deco


@handler("notify.customer")
def _notify(payload):
    # No SMS/e-mail/WhatsApp provider is contracted yet: messages are recorded, not sent (documented limitation).
    log.info("notification recorded (no provider configured)", extra={"topic": "notify.customer"})


@handler("notify.order_confirmed")
def _order_confirmed(payload):
    log.info("order confirmation recorded (no provider configured)", extra={"topic": "notify.order_confirmed"})


@handler("alert.payment")
def _payment_alert(payload):
    # Visible in the logs/monitoring; the order itself is flagged "needs attention" in the admin panel.
    log.warning("payment alert", extra={"topic": "alert.payment", "reason": payload.get("reason")})


@handler("privacy.request")
def _privacy_request(payload):
    log.info("privacy request recorded for manual handling", extra={"topic": "privacy.request", "kind": payload.get("kind")})


def process_outbox(limit=100):
    from apps.core.models import OutboxEvent
    now = timezone.now()
    done = 0
    with transaction.atomic():
        events = list(OutboxEvent.objects.select_for_update(skip_locked=True)
                      .filter(status__in=["pending", "failed"]).exclude(next_attempt_at__gt=now).order_by("created_at")[:limit])
        for ev in events:
            fn = HANDLERS.get(ev.topic)
            ev.attempts += 1
            try:
                if fn is None:
                    raise LookupError(f"no handler for topic {ev.topic}")
                fn(ev.payload)
                ev.status, ev.processed_at, ev.last_error = "done", now, ""
                done += 1
            except Exception as exc:  # retry with exponential backoff, then dead-letter
                ev.last_error = str(exc)[:500]
                ev.status = "dead" if ev.attempts >= ev.max_attempts else "failed"
                ev.next_attempt_at = now + datetime.timedelta(seconds=min(3600, 30 * 2 ** ev.attempts))
            ev.save()
    return done


def run_once():
    from apps.imports.services import run_queued
    from apps.inventory.services import expire_reservations
    from apps.payments import services as pay
    from apps.sales.services import expire_unpaid_orders
    steps = [("outbox", process_outbox), ("reconcile_pending", pay.reconcile_pending), ("expire_unpaid", expire_unpaid_orders),
             ("expire_reservations", expire_reservations), ("retry_events", pay.retry_failed_events),
             ("retry_refunds", pay.retry_pending_refunds), ("imports", run_queued)]
    out = {}
    for name, fn in steps:
        try:
            out[name] = fn()
        except Exception:  # one failing task must not stop the others
            log.exception("worker step failed", extra={"step": name})
            out[name] = "error"
    return out


class Command(BaseCommand):
    help = "Run background jobs"

    def add_arguments(self, parser):
        parser.add_argument("--once", action="store_true")
        parser.add_argument("--interval", type=int, default=15)

    def handle(self, *args, **opts):
        while True:
            result = run_once()
            if opts["once"]:
                self.stdout.write(str({k: (len(v) if isinstance(v, (list, tuple)) else v) for k, v in result.items()}))
                return
            time.sleep(opts["interval"])
