from django.conf import settings

from .logging import get_correlation_id


def site_context(request):
    lang = getattr(request, "lang", "ar")
    return {
        "lang": lang,
        "dir": "rtl" if lang == "ar" else "ltr",
        "other_lang": "en" if lang == "ar" else "ar",
        "dac_env": settings.DAC["ENVIRONMENT"],
        "correlation_id": get_correlation_id(),
    }
