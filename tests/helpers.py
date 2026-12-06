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


def mail_code(email):
    """The 6-digit code in the last message sent to `email` (test mail outbox)."""
    import re

    from django.core import mail
    msg = [m for m in mail.outbox if email in m.to][-1]
    return re.search(r"\b(\d{6})\b", msg.body).group(1)


def register_member(c, username, password, name="Buyer", phone="+96551111111", email=None, lang="en"):
    email = email or f"{username}@example.invalid"
    r = c.post(f"/{lang}/account/register/", {"username": username, "name": name, "phone": phone, "email": email,
                                              "password": password, "password2": password})
    assert r.status_code == 302 and r["Location"].endswith("/account/verify/"), r.content[:300]
    r = c.post(f"/{lang}/account/verify/", {"code": mail_code(email)})
    assert r.status_code == 302 and r["Location"].endswith("/account/")
    return r
