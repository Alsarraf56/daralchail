import os

os.environ.setdefault("DAC_TESTING", "1")
os.environ.setdefault("MFA_REQUIRED_FOR_STAFF", "1")
os.environ.setdefault("SANDBOX_WEBHOOK_SECRET", "test-webhook-secret")

from .settings import *  # noqa: E402,F401,F403

PASSWORD_HASHERS = ["django.contrib.auth.hashers.MD5PasswordHasher"]  # tests only: fast hashing
MEDIA_ROOT = BASE_DIR / ".test_media"  # noqa: F405
REST_FRAMEWORK = {**REST_FRAMEWORK, "DEFAULT_THROTTLE_RATES": {"anon": "100000/min", "user": "100000/min"}}  # noqa: F405
EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
DAC = {**DAC, "EMAIL_ENABLED": True}  # noqa: F405
