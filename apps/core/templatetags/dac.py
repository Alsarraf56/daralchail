from decimal import Decimal

from django import template
from django.utils.html import format_html

from apps.core.i18n import tr
from apps.core.money import q

register = template.Library()


def _lang(context):
    req = context.get("request")
    return getattr(req, "lang", None) or context.get("lang") or "ar"


@register.simple_tag(takes_context=True)
def t(context, key, **kwargs):
    return tr(key, _lang(context), **kwargs)


@register.simple_tag(takes_context=True)
def loc(context, obj, field="name"):
    """Pick obj.<field>_ar or obj.<field>_en with fallback."""
    lang = _lang(context)
    if obj is None:
        return ""
    if isinstance(obj, dict):
        return obj.get(f"{field}_{lang}") or obj.get(f"{field}_ar") or ""
    return getattr(obj, f"{field}_{lang}", "") or getattr(obj, f"{field}_ar", "") or ""


@register.simple_tag(takes_context=True)
def money(context, value, currency="KWD", precision=3):
    if value is None or value == "":
        return ""
    lang = _lang(context)
    label = "د.ك" if (lang == "ar" and currency == "KWD") else currency
    amount = q(Decimal(str(value)), int(precision))
    # <bdi> isolates mixed-direction numbers (UX-01)
    return format_html('<bdi class="money">{} {}</bdi>', f"{amount:,}", label)


@register.simple_tag(takes_context=True)
def lang_url(context, path, lang=None):
    lang = lang or _lang(context)
    return f"/{lang}{path}"


@register.filter
def get(d, key):
    try:
        return d.get(key)
    except AttributeError:
        return None


# Content labels are entered once (e.g. "500 مل"); on English pages the unit words are shown in English.
_CONTENT_UNITS_EN = {"مل": "ml", "لتر": "L", "كغ": "kg", "غ": "g", "م": "m", "حبة": "pcs", "حبات": "pcs", "علب": "boxes",
                     "لفات": "rolls", "كيس": "bags", "عود": "buds", "منديل": "sheets", "كبسولة": "capsules", "قرص": "tablets",
                     "كوب": "cups", "زوج": "pair"}


@register.simple_tag(takes_context=True)
def content(context, label):
    if not label or _lang(context) == "ar":
        return label or ""
    return " ".join(_CONTENT_UNITS_EN.get(w, w) for w in str(label).split())


@register.simple_tag(takes_context=True)
def code(context, value):
    """Label for a stored status/kind code in the page language (admin panel)."""
    from apps.adminpanel.labels import label
    return label(value, _lang(context))


_CAT_ICONS = {}


@register.simple_tag
def cat_icon(slug):
    """Category tile icon: /static/img/cat-<slug>.svg when it exists, else the brand mark (no broken images)."""
    if slug not in _CAT_ICONS:
        from django.contrib.staticfiles import finders
        name = f"img/cat-{slug}.svg"
        _CAT_ICONS[slug] = f"/static/{name}" if finders.find(name) else "/static/img/logo-mark.svg"
    return _CAT_ICONS[slug]
