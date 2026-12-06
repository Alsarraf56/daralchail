"""Dar Al Chail settings. All secrets come from the environment; see .env.example."""
import os
from pathlib import Path
from urllib.parse import urlparse

BASE_DIR = Path(__file__).resolve().parent.parent


def env(name, default=None):
    return os.environ.get(name, default)


def env_bool(name, default=False):
    return str(env(name, str(default))).lower() in ("1", "true", "yes", "on")


# Load a local .env file if present (development only; never committed).
_env_file = BASE_DIR / ".env"
if _env_file.exists():
    for raw in _env_file.read_text(encoding="utf-8").splitlines():
        raw = raw.strip()
        if raw and not raw.startswith("#") and "=" in raw:
            k, v = raw.split("=", 1)
            os.environ.setdefault(k.strip(), v.strip())

DEBUG = env_bool("DJANGO_DEBUG", False)
SECRET_KEY = env("DJANGO_SECRET_KEY")
if not SECRET_KEY:
    if DEBUG or env_bool("DAC_TESTING", False):
        SECRET_KEY = "insecure-dev-only-key-do-not-use-in-production"
    else:
        raise RuntimeError("DJANGO_SECRET_KEY must be set outside DEBUG")

ALLOWED_HOSTS = [h.strip() for h in env("DJANGO_ALLOWED_HOSTS", "localhost,127.0.0.1,testserver").split(",") if h.strip()]
CSRF_TRUSTED_ORIGINS = [h.strip() for h in env("DJANGO_CSRF_TRUSTED_ORIGINS", "").split(",") if h.strip()]
# Render sets RENDER_EXTERNAL_HOSTNAME (e.g. daralchail.onrender.com) on every web service: trust it automatically.
_render_host = env("RENDER_EXTERNAL_HOSTNAME")
if _render_host:
    ALLOWED_HOSTS.append(_render_host)
    CSRF_TRUSTED_ORIGINS.append(f"https://{_render_host}")

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "rest_framework",
    "apps.core",
    "apps.iam",
    "apps.catalog",
    "apps.pricing",
    "apps.tax",
    "apps.inventory",
    "apps.purchasing",
    "apps.sales",
    "apps.payments",
    "apps.shipping",
    "apps.returns",
    "apps.ledger",
    "apps.cms",
    "apps.imports",
    "apps.reports",
    "apps.storefront",
    "apps.adminpanel",
    "apps.api",
]

MIDDLEWARE = [
    "apps.core.middleware.LivenessMiddleware",
    "django.middleware.security.SecurityMiddleware",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "apps.core.middleware.CorrelationIdMiddleware",
    "apps.core.middleware.SecurityHeadersMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "apps.core.middleware.LanguageMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "apps.iam.middleware.SessionRevocationMiddleware",
    "apps.iam.middleware.StaffMFAMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
    "apps.core.middleware.BusinessErrorPageMiddleware",
]

ROOT_URLCONF = "config.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [BASE_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "apps.core.context.site_context",
            ],
            "builtins": ["apps.core.templatetags.dac"],
        },
    },
]

WSGI_APPLICATION = "config.wsgi.application"

_database_url = env("DATABASE_URL")
if not _database_url:
    raise RuntimeError("DATABASE_URL must be set (see .env.example)")
_db = urlparse(_database_url)
DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.postgresql",
        "NAME": _db.path.lstrip("/"),
        "USER": _db.username,
        "PASSWORD": _db.password,
        "HOST": _db.hostname,
        "PORT": _db.port or 5432,
        "CONN_MAX_AGE": int(env("DB_CONN_MAX_AGE", "60")),
        "ATOMIC_REQUESTS": False,
    }
}

AUTH_USER_MODEL = "iam.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator"},
    {"NAME": "django.contrib.auth.password_validation.MinimumLengthValidator", "OPTIONS": {"min_length": 10}},
    {"NAME": "django.contrib.auth.password_validation.CommonPasswordValidator"},
    {"NAME": "django.contrib.auth.password_validation.NumericPasswordValidator"},
]
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.PBKDF2PasswordHasher",  # Django default; Argon2 may be added when argon2-cffi is approved
]

LANGUAGE_CODE = "ar"
FORMAT_MODULE_PATH = ["config.formats"]
LANGUAGES = [("ar", "العربية"), ("en", "English")]
TIME_ZONE = "Asia/Kuwait"
USE_I18N = True
USE_TZ = True

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
STATICFILES_DIRS = [BASE_DIR / "static"]
MEDIA_URL = "/media/"
MEDIA_ROOT = Path(env("MEDIA_ROOT", str(BASE_DIR / "media")))
DATA_UPLOAD_MAX_MEMORY_SIZE = 20 * 1024 * 1024
FILE_UPLOAD_MAX_MEMORY_SIZE = 5 * 1024 * 1024

DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
LOGIN_URL = "/accounts/login/"

# Sessions and cookies
SESSION_COOKIE_AGE = int(env("SESSION_COOKIE_AGE", str(60 * 60 * 8)))
SESSION_EXPIRE_AT_BROWSER_CLOSE = False
SESSION_COOKIE_HTTPONLY = True
SESSION_COOKIE_SAMESITE = "Lax"
CSRF_COOKIE_SAMESITE = "Lax"
SESSION_COOKIE_SECURE = env_bool("SECURE_COOKIES", not DEBUG)
CSRF_COOKIE_SECURE = env_bool("SECURE_COOKIES", not DEBUG)
SECURE_SSL_REDIRECT = env_bool("SECURE_SSL_REDIRECT", False)
SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_HSTS_SECONDS = int(env("SECURE_HSTS_SECONDS", "0"))
# Subdomain/preload HSTS are owner decisions (they affect every subdomain of daralchail.com): off until approved.
SECURE_HSTS_INCLUDE_SUBDOMAINS = env_bool("SECURE_HSTS_INCLUDE_SUBDOMAINS", False)
SECURE_HSTS_PRELOAD = env_bool("SECURE_HSTS_PRELOAD", False)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = "strict-origin-when-cross-origin"
X_FRAME_OPTIONS = "DENY"

REST_FRAMEWORK = {
    "URL_FORMAT_OVERRIDE": None,  # ?format=csv|xlsx is handled by report views
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.AllowAny"],
    "EXCEPTION_HANDLER": "apps.api.errors.exception_handler",
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.AnonRateThrottle", "rest_framework.throttling.UserRateThrottle"],
    "DEFAULT_THROTTLE_RATES": {"anon": env("THROTTLE_ANON", "120/min"), "user": env("THROTTLE_USER", "600/min")},
    "COERCE_DECIMAL_TO_STRING": True,
}

CACHES = {"default": {"BACKEND": "django.core.cache.backends.locmem.LocMemCache"}}

# Business configuration that is environment-level (everything else lives in core.Setting, editable in admin)
DAC = {
    "MFA_REQUIRED_FOR_STAFF": env_bool("MFA_REQUIRED_FOR_STAFF", True),
    # Payment methods are chosen in Control panel → Payment methods; provider keys are read from the environment
    # (MYFATOORAH_*, TAP_SECRET_KEY, UPAYMENTS_*, HESABE_*). The sandbox simulator is never offered in production.
    "SANDBOX_WEBHOOK_SECRET": env("SANDBOX_WEBHOOK_SECRET", "sandbox-dev-secret-change-me"),
    "PUBLIC_BASE_URL": env("PUBLIC_BASE_URL", "http://localhost:8000"),
    "ENVIRONMENT": env("DAC_ENVIRONMENT", "development"),
}

# Outgoing email (verification codes, password reset). Any SMTP service works (Brevo, Zoho, Google Workspace,
# Microsoft 365, Amazon SES...). Credentials come from the host's secret manager only.
EMAIL_HOST = env("EMAIL_HOST", "")
EMAIL_PORT = int(env("EMAIL_PORT", "587"))
EMAIL_HOST_USER = env("EMAIL_HOST_USER", "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", "")
EMAIL_USE_TLS = env_bool("EMAIL_USE_TLS", EMAIL_PORT == 587)
EMAIL_USE_SSL = env_bool("EMAIL_USE_SSL", EMAIL_PORT == 465)
EMAIL_TIMEOUT = 15
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", "Dar Al Chail <no-reply@daralchail.com>")
SERVER_EMAIL = DEFAULT_FROM_EMAIL
if EMAIL_HOST:
    EMAIL_BACKEND = "django.core.mail.backends.smtp.EmailBackend"
elif env_bool("EMAIL_CONSOLE", False):
    EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"  # development: codes printed to the log
else:
    EMAIL_BACKEND = "django.core.mail.backends.dummy.EmailBackend"
DAC["EMAIL_ENABLED"] = bool(EMAIL_HOST) or env_bool("EMAIL_CONSOLE", False)

# Fail closed: refuse to start a production process with development-grade settings (NFR-01/04).
if DAC["ENVIRONMENT"] == "production":
    _problems = []
    if DEBUG:
        _problems.append("DJANGO_DEBUG must be 0")
    if not DAC["MFA_REQUIRED_FOR_STAFF"]:
        _problems.append("MFA_REQUIRED_FOR_STAFF must be 1")
    if not SESSION_COOKIE_SECURE:
        _problems.append("SECURE_COOKIES must be 1")
    if _problems:
        raise RuntimeError("Unsafe production configuration: " + "; ".join(_problems))

LOGGING = {
    "version": 1,
    "disable_existing_loggers": False,
    "formatters": {"json": {"()": "apps.core.logging.JsonFormatter"}},
    "filters": {"cid": {"()": "apps.core.logging.CorrelationFilter"}},
    "handlers": {"console": {"class": "logging.StreamHandler", "formatter": "json", "filters": ["cid"]}},
    "root": {"handlers": ["console"], "level": env("LOG_LEVEL", "INFO")},
    "loggers": {"django.db.backends": {"level": "WARNING"}},
}
