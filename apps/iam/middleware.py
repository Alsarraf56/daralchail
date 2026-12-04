from django.conf import settings
from django.contrib.auth import logout
from django.http import JsonResponse
from django.shortcuts import redirect

STAFF_PREFIXES = ("/admin-panel/", "/django-admin/", "/api/v1/admin/")
MFA_EXEMPT = ("/admin-panel/mfa/", "/admin-panel/login/", "/admin-panel/logout/")


class SessionRevocationMiddleware:
    """T39: bumping user.session_version or deactivating a user kills existing sessions."""

    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        user = getattr(request, "user", None)
        if user is not None and user.is_authenticated:
            if not user.is_active or request.session.get("sv") != user.session_version:
                logout(request)
        return self.get_response(request)


class StaffMFAMiddleware:
    def __init__(self, get_response):
        self.get_response = get_response

    def __call__(self, request):
        path = request.path
        if path.startswith(STAFF_PREFIXES) and not path.startswith(MFA_EXEMPT):
            user = request.user
            if user.is_authenticated and user.is_staff and settings.DAC["MFA_REQUIRED_FOR_STAFF"]:
                if not request.session.get("mfa_ok"):
                    if path.startswith("/api/"):
                        return JsonResponse({"code": "mfa_required", "message_en": "MFA verification required",
                                             "message_ar": "مطلوب التحقق الثنائي", "field_errors": {},
                                             "correlation_id": getattr(request, "correlation_id", None)}, status=401)
                    return redirect("/admin-panel/mfa/")
        return self.get_response(request)
