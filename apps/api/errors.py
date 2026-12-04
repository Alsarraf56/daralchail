"""API-01 error format: {code, message_ar, message_en, field_errors, correlation_id}. Never a stack trace."""
import logging

from django.core.exceptions import ObjectDoesNotExist, ValidationError
from django.http import Http404
from rest_framework import exceptions as drf_exc
from rest_framework.response import Response

from apps.core.errors import BusinessError
from apps.core.logging import get_correlation_id

log = logging.getLogger("dac.api")

MAP = {
    drf_exc.NotAuthenticated: (401, "not_authenticated", "Authentication required", "يجب تسجيل الدخول"),
    drf_exc.AuthenticationFailed: (401, "authentication_failed", "Authentication failed", "فشل التحقق من الهوية"),
    drf_exc.PermissionDenied: (403, "permission_denied", "Permission denied", "ليس لديك صلاحية"),
    drf_exc.NotFound: (404, "not_found", "Not found", "غير موجود"),
    drf_exc.MethodNotAllowed: (405, "method_not_allowed", "Method not allowed", "الطريقة غير مسموحة"),
    drf_exc.Throttled: (429, "rate_limited", "Too many requests", "طلبات كثيرة، حاول لاحقاً"),
    drf_exc.ParseError: (400, "malformed_request", "Malformed request", "طلب غير صالح"),
    drf_exc.UnsupportedMediaType: (415, "unsupported_media_type", "Unsupported media type", "نوع المحتوى غير مدعوم"),
}


def body(code, en, ar, field_errors=None):
    return {"code": code, "message_en": en, "message_ar": ar, "field_errors": field_errors or {}, "correlation_id": get_correlation_id()}


def exception_handler(exc, context):
    if isinstance(exc, BusinessError):
        return Response(exc.as_dict(get_correlation_id()), status=exc.status)
    if isinstance(exc, (Http404, ObjectDoesNotExist)):
        return Response(body("not_found", "Not found", "غير موجود"), status=404)
    if isinstance(exc, drf_exc.ValidationError):
        fe = exc.detail if isinstance(exc.detail, dict) else {"non_field": exc.detail}
        return Response(body("validation_error", "Invalid input", "مدخلات غير صالحة", fe), status=422)
    if isinstance(exc, ValidationError):
        return Response(body("validation_error", "Invalid input", "مدخلات غير صالحة", getattr(exc, "message_dict", {"non_field": exc.messages})), status=422)
    for cls, (status, code, en, ar) in MAP.items():
        if isinstance(exc, cls):
            return Response(body(code, en, ar), status=status)
    log.exception("unhandled API error")
    return Response(body("server_error", "Unexpected error", "خطأ غير متوقع"), status=500)
