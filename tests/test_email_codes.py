"""Sign-up email verification and forgotten password, with codes sent by email."""
from django.core import mail
from django.test import Client

from apps.iam.models import OneTimeCode, User
from apps.sales.models import Customer
from tests.helpers import mail_code, register_member

PW = "Very-Long-Passphrase-42"


def _reg(c, username="ali", email="ali@example.invalid"):
    return c.post("/ar/account/register/", {"username": username, "name": "Ali", "phone": "+96551111111", "email": email,
                                            "password": PW, "password2": PW})


def test_signup_requires_email_code_before_account_works(shop):
    c = Client()
    r = _reg(c)
    assert r["Location"] == "/ar/account/verify/"
    u = User.objects.get(username="ali")
    assert not u.is_active and len(mail.outbox) == 1
    msg = mail.outbox[0]
    assert msg.to == ["ali@example.invalid"] and "no-reply@daralchail.com" in msg.from_email
    code = mail_code("ali@example.invalid")
    assert code not in str(OneTimeCode.objects.values_list("code_hash", flat=True))  # only a hash is stored
    # cannot log in before verifying: logging in sends the person back to the code page
    c2 = Client()
    assert c2.post("/ar/account/login/", {"username": "ali", "password": PW})["Location"] == "/ar/account/verify/"
    # wrong code
    assert "الرمز غير صحيح" in c.post("/ar/account/verify/", {"code": "000000" if code != "000000" else "111111"}).content.decode()
    r = c.post("/ar/account/verify/", {"code": mail_code("ali@example.invalid")})
    assert r["Location"] == "/ar/account/"
    u.refresh_from_db()
    assert u.is_active and Customer.objects.get(user=u).email_verified_at
    # email works as a login name
    c3 = Client()
    assert c3.post("/ar/account/login/", {"username": "ALI@example.invalid", "password": PW})["Location"] == "/ar/account/"


def test_code_locks_after_five_wrong_tries_and_email_unique(shop):
    c = Client()
    _reg(c)
    code = mail_code("ali@example.invalid")
    wrong = "123456" if code != "123456" else "654321"
    for _ in range(5):
        c.post("/ar/account/verify/", {"code": wrong})
    c.post("/ar/account/verify/", {"code": code})
    assert not User.objects.get(username="ali").is_active  # the right code no longer works after 5 misses
    r = _reg(Client(), username="other", email="ALI@example.invalid")
    assert r.status_code == 200 and "مسجّل بحساب آخر" in r.content.decode()


def test_forgot_password_flow_and_no_enumeration(shop):
    c = Client()
    register_member(c, "sara", PW, email="sara@example.invalid", lang="ar")
    old_sv = User.objects.get(username="sara").session_version
    mail.outbox.clear()
    anon = Client()
    r1 = anon.post("/ar/account/forgot/", {"email": "nobody@example.invalid"})
    r2 = Client().post("/ar/account/forgot/", {"email": "sara@example.invalid"})
    assert r1["Location"] == r2["Location"] == "/ar/account/reset/"  # same answer either way
    assert len(mail.outbox) == 1 and mail.outbox[0].to == ["sara@example.invalid"]
    c2 = Client()
    c2.post("/ar/account/forgot/", {"email": "sara@example.invalid"})  # within 60 s: no second email
    assert len(mail.outbox) == 1
    code = mail_code("sara@example.invalid")
    new = "Another-Long-Passphrase-77"
    r = c2.post("/ar/account/reset/", {"code": code, "password": new, "password2": new})
    assert r["Location"] == "/ar/account/login/"
    u = User.objects.get(username="sara")
    assert u.check_password(new) and u.session_version == old_sv + 1
    assert c.get("/ar/account/").status_code == 302  # the old session was signed out
    # a used code cannot be replayed
    c2.session["reset_email"] = "sara@example.invalid"
    s = c2.session
    s["reset_email"] = "sara@example.invalid"
    s.save()
    r = c2.post("/ar/account/reset/", {"code": code, "password": PW + "x", "password2": PW + "x"})
    assert r.status_code == 200 and not User.objects.get(username="sara").check_password(PW + "x")


def test_staff_cannot_reset_through_the_store(shop):
    w = shop
    owner = w.u["owner"]
    Customer.objects.create(company=w.company, user=owner, name="x", phone="1", email="boss@example.invalid")
    mail.outbox.clear()
    Client().post("/ar/account/forgot/", {"email": "boss@example.invalid"})
    assert mail.outbox == []
