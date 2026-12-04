import re
import uuid

from django.conf import settings
from django.utils import translation

from .logging import set_correlation_id

_CID_RE = re.compile(r"^[A-Za-z0-9\-]{8,64}$")


class CorrelationIdMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        cid = request.headers.get("X-Correlation-ID", "")
        if not _CID_RE.match(cid):
            cid = uuid.uuid4().hex
        request.correlation_id = cid
        set_correlation_id(cid)
        response = self.get_response(request)
        response["X-Correlation-ID"] = cid
        return response


class SecurityHeadersMiddleware:
    CSP = (
        "default-src 'self'; img-src 'self' data:; style-src 'self'; script-src 'self'; "
        "font-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'self'; form-action 'self'"
    )

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        response = self.get_response(request)
        if request.path.startswith("/django-admin/"):
            # Django admin ships inline scripts/styles in a few widgets
            response.setdefault("Content-Security-Policy", self.CSP.replace("style-src 'self'", "style-src 'self' 'unsafe-inline'").replace("script-src 'self'", "script-src 'self' 'unsafe-inline'"))
        else:
            response.setdefault("Content-Security-Policy", self.CSP)
        response.setdefault("Permissions-Policy", "geolocation=(), camera=(), microphone=()")
        response.setdefault("Cross-Origin-Opener-Policy", "same-origin")
        return response


class LanguageMiddleware:
    """Language from URL prefix (/ar/, /en/), then ?lang=, then cookie, else Arabic."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        codes = [c for c, _ in settings.LANGUAGES]
        parts = request.path.strip("/").split("/")
        lang = None
        if parts and parts[0] in codes:
            lang = parts[0]
        elif request.GET.get("lang") in codes:
            lang = request.GET["lang"]
        else:
            lang = request.COOKIES.get("dac_lang") if request.COOKIES.get("dac_lang") in codes else "ar"
        request.lang = lang
        request.dir = "rtl" if lang == "ar" else "ltr"
        translation.activate(lang)
        response = self.get_response(request)
        if request.COOKIES.get("dac_lang") != lang:
            response.set_cookie("dac_lang", lang, max_age=60 * 60 * 24 * 365, samesite="Lax", httponly=True)
        response.setdefault("Content-Language", lang)
        return response


class BusinessErrorPageMiddleware:
    """HTML views: a BusinessError / PermissionDeniedError that escapes a view becomes a friendly page with the
    right status (403/404/409/422) instead of a 500. The API has its own JSON handler."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        return self.get_response(request)

    def process_exception(self, request, exception):
        from django.shortcuts import render

        from apps.core.errors import BusinessError
        if not isinstance(exception, BusinessError) or request.path.startswith("/api/"):
            return None
        lang = getattr(request, "lang", "ar")
        msg = exception.message_ar if lang == "ar" else exception.message_en
        if exception.status == 403:
            msg = "ليس لديك صلاحية لهذه الصفحة." if lang == "ar" else "You do not have permission for this page."
        return render(request, "admin/error.html", {"lang": lang, "dir": "rtl" if lang == "ar" else "ltr", "message": msg,
                                                    "status": exception.status}, status=exception.status)


class LivenessMiddleware:
    """Answer the platform's liveness probe at /healthz before host validation and HTTPS redirect.

    Hosting platforms probe from inside their network with an internal Host header and plain HTTP; this endpoint
    returns a fixed body, touches no database and reveals nothing. Deeper checks stay at /api/v1/health."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        if request.path_info == "/healthz":
            from django.http import HttpResponse
            return HttpResponse("ok", content_type="text/plain")
        return self.get_response(request)
