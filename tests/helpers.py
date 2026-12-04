import uuid

from apps.payments import services as pay
from apps.payments.providers import SandboxProvider
from apps.sales import services as sales
from tests.conftest import ADDRESS, CONTACT


def order(w, items, zone=None, coupons=(), key=None, **kw):
    return sales.place_order(w.company, items, CONTACT, ADDRESS, zone or w.zone, key or uuid.uuid4().hex,
                             coupon_codes=coupons, terms_accepted=True, **kw)


def pay_order(o, outcome="captured", deliver_webhook=True):
    attempt = pay.start_payment(o)
    body, headers = SandboxProvider().simulate_customer_payment(attempt.provider_ref, outcome)
    if deliver_webhook:
        status, _ = pay.handle_webhook("sandbox", body, headers)
        assert status == 200
    attempt.refresh_from_db()
    return attempt, body, headers


def fulfil_and_deliver(w, o):
    ships = sales.start_picking(w.u["warehouse_manager"], o)
    for s in ships:
        sales.pack(w.u["warehouse_manager"], s)
        sales.dispatch(w.u["warehouse_manager"], s, carrier=w.carrier)
        sales.deliver(w.u["general_manager"], s, proof="signed")
    o.refresh_from_db()
    return ships
