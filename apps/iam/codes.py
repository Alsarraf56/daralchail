"""Email one-time codes for customer account verification and password reset.

* 6 digits, valid 15 minutes, at most 5 wrong tries per code, at most 5 codes per hour per account.
* Only an HMAC of the code is stored; codes are never logged or written to audit rows.
* Responses never reveal whether an email address has an account (no enumeration).
"""
import hashlib
import hmac
import secrets
from datetime import timedelta

from django.conf import settings
from django.core.mail import EmailMultiAlternatives
from django.utils import timezone
from django.utils.html import escape

from apps.core.services import audit

from .models import OneTimeCode

TTL = timedelta(minutes=15)
MAX_TRIES = 5
MAX_PER_HOUR = 5
RESEND_GAP = timedelta(seconds=60)


def email_enabled():
    return bool(settings.DAC.get("EMAIL_ENABLED"))


def _hash(user_id, purpose, code):
    return hmac.new(settings.SECRET_KEY.encode(), f"{user_id}:{purpose}:{code}".encode(), hashlib.sha256).hexdigest()


def can_send(user, purpose):
    """(ok, reason). Rate limits per account."""
    now = timezone.now()
    recent = OneTimeCode.objects.filter(user=user, purpose=purpose, created_at__gte=now - timedelta(hours=1))
    if recent.count() >= MAX_PER_HOUR:
        return False, "hourly_limit"
    last = recent.order_by("-created_at").first()
    if last and now - last.created_at < RESEND_GAP:
        return False, "too_soon"
    return True, ""


TEXT = {
    "verify": ("رمز تفعيل حسابك في دار الجيل", "Your Dar Al Chail verification code",
               "رمز تفعيل حسابك هو:", "Your verification code is:"),
    "reset": ("رمز إعادة تعيين كلمة المرور — دار الجيل", "Dar Al Chail password reset code",
              "رمز إعادة تعيين كلمة المرور هو:", "Your password reset code is:"),
}


def send_code(user, purpose, email, lang="ar"):
    """Create a fresh code (older ones stop working) and email it. Returns True if handed to the mail server."""
    ok, _ = can_send(user, purpose)
    if not ok or not email:
        return False
    OneTimeCode.objects.filter(user=user, purpose=purpose, used_at__isnull=True).update(used_at=timezone.now())
    code = f"{secrets.randbelow(10 ** 6):06d}"
    OneTimeCode.objects.create(user=user, purpose=purpose, code_hash=_hash(user.pk, purpose, code),
                               expires_at=timezone.now() + TTL)
    s_ar, s_en, l_ar, l_en = TEXT[purpose]
    subject = s_ar if lang == "ar" else s_en
    note_ar = "الرمز صالح لمدة 15 دقيقة. إذا لم تطلب هذا الرمز تجاهل الرسالة ولا تشاركه مع أحد."
    note_en = "The code is valid for 15 minutes. If you did not ask for it, ignore this email and never share it."
    text = f"{l_ar} {code}\n{note_ar}\n\n{l_en} {code}\n{note_en}\n\nدار الجيل — Dar Al Chail"
    html = (f'<div style="font-family:Tahoma,Arial,sans-serif;max-width:480px;margin:auto;padding:24px;color:#0F2A4A">'
            f'<h2 style="margin:0 0 16px">دار الجيل <span style="color:#888;font-size:14px">Dar Al Chail</span></h2>'
            f'<p dir="rtl" style="text-align:right">{escape(l_ar)}</p>'
            f'<p style="font-size:32px;letter-spacing:8px;font-weight:bold;text-align:center;background:#F3F6FA;'
            f'border-radius:12px;padding:16px;margin:16px 0" dir="ltr">{code}</p>'
            f'<p dir="rtl" style="text-align:right;color:#555;font-size:13px">{escape(note_ar)}</p>'
            f'<p dir="ltr" style="color:#555;font-size:13px">{escape(note_en)}</p></div>')
    msg = EmailMultiAlternatives(subject, text, settings.DEFAULT_FROM_EMAIL, [email])
    msg.attach_alternative(html, "text/html")
    try:
        msg.send(fail_silently=False)
    except Exception as exc:  # SMTP down / bad credentials: never crash the page, never log the code
        audit("auth.code.send_failed", "User", user.pk, outcome="error", reason=f"{purpose}: {type(exc).__name__}")
        return False
    audit("auth.code.sent", "User", user.pk, reason=purpose)
    return True


def check_code(user, purpose, code):
    """True once for the right, unexpired code. Wrong tries count against the code."""
    code = "".join(ch for ch in str(code or "") if ch.isdigit())
    row = (OneTimeCode.objects.filter(user=user, purpose=purpose, used_at__isnull=True, expires_at__gt=timezone.now())
           .order_by("-created_at").first())
    if row is None or row.attempts >= MAX_TRIES:
        return False
    if len(code) != 6 or not hmac.compare_digest(row.code_hash, _hash(user.pk, purpose, code)):
        row.attempts += 1
        row.save(update_fields=["attempts"])
        audit("auth.code.wrong", "User", user.pk, outcome="denied", reason=purpose)
        return False
    row.used_at = timezone.now()
    row.save(update_fields=["used_at"])
    return True
