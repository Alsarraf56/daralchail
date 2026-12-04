"""Business errors carrying bilingual messages (API-01 error format)."""


class BusinessError(Exception):
    status = 422

    def __init__(self, code, message_en, message_ar=None, field_errors=None, status=None):
        super().__init__(message_en)
        self.code = code
        self.message_en = message_en
        self.message_ar = message_ar or message_en
        self.field_errors = field_errors or {}
        if status:
            self.status = status

    def as_dict(self, correlation_id=None):
        return {
            "code": self.code,
            "message_ar": self.message_ar,
            "message_en": self.message_en,
            "field_errors": self.field_errors,
            "correlation_id": correlation_id,
        }


class PermissionDeniedError(BusinessError):
    status = 403

    def __init__(self, perm, message_ar="ليس لديك صلاحية لهذا الإجراء"):
        super().__init__("permission_denied", f"Missing permission: {perm}", message_ar)
        self.perm = perm


class ConflictError(BusinessError):
    status = 409


class NotFoundError(BusinessError):
    status = 404
