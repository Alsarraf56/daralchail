"""CMS with versioning, scheduling and rollback (CMS-01, T51). Blocks are structured data; no raw HTML/JS."""
from django.db import transaction
from django.db.models import Max
from django.utils import timezone
from django.utils.dateparse import parse_datetime

from apps.core.errors import BusinessError
from apps.core.services import audit
from apps.iam.authz import require

from .models import BLOCK_TYPES, PageVersion

ALLOWED_KEYS = {"type", "id", "locales", "device", "start", "end", "title_ar", "title_en", "subtitle_ar", "subtitle_en",
                "text_ar", "text_en", "image", "link", "items", "source", "limit", "category", "tag", "cta_ar", "cta_en",
                "style"}


def validate_blocks(blocks):
    if not isinstance(blocks, list):
        raise BusinessError("blocks_invalid", "Blocks must be a list", "المحتوى غير صالح")
    for i, b in enumerate(blocks):
        if not isinstance(b, dict) or b.get("type") not in BLOCK_TYPES:
            raise BusinessError("block_type", f"Block {i}: unknown type", f"الكتلة {i}: نوع غير معروف")
        extra = set(b) - ALLOWED_KEYS
        if extra:
            raise BusinessError("block_keys", f"Block {i}: unsupported fields {sorted(extra)}", f"الكتلة {i}: حقول غير مدعومة")
        link = str(b.get("link", ""))
        if link and not (link.startswith("/") and not link.startswith("//")):
            raise BusinessError("block_link", f"Block {i}: only internal links are allowed", f"الكتلة {i}: الروابط الداخلية فقط")
        img = str(b.get("image", ""))
        if img and not img.startswith("/static/") and not img.startswith("/media/"):
            raise BusinessError("block_image", f"Block {i}: image must be an uploaded asset", f"الكتلة {i}: الصورة يجب أن تكون من الوسائط")
    return blocks


def save_draft(actor, page, blocks, note=""):
    require(actor, "cms.edit", company=page.company)
    validate_blocks(blocks)
    with transaction.atomic():
        n = (page.versions.aggregate(m=Max("version"))["m"] or 0) + 1
        v = PageVersion.objects.create(page=page, version=n, blocks=blocks, created_by=actor, note=note[:200])
        audit("cms.draft", "Page", page.pk, actor=actor, company=page.company, after={"version": n})
    return v


def publish(actor, version, publish_at=None):
    require(actor, "cms.publish", company=version.page.company)
    with transaction.atomic():
        version.state = "published"
        version.publish_at = publish_at or timezone.now()
        version.published_by = actor
        version.save()
        audit("cms.publish", "Page", version.page_id, actor=actor, company=version.page.company,
              after={"version": version.version, "publish_at": version.publish_at})
    return version


def rollback(actor, page, to_version):
    """Re-publishes a copy of an earlier version as a new version (history is never rewritten)."""
    old = page.versions.get(version=to_version)
    v = save_draft(actor, page, old.blocks, note=f"rollback to v{to_version}")
    return publish(actor, v)


def live_version(page, at=None):
    at = at or timezone.now()
    return page.versions.filter(state="published", publish_at__lte=at).order_by("-publish_at", "-version").first()


def visible_blocks(page, lang, device="all", at=None):
    at = at or timezone.now()
    v = live_version(page, at)
    if not v:
        return []
    out = []
    for b in v.blocks:
        if b.get("locales") and lang not in b["locales"]:
            continue
        if b.get("device") not in (None, "", "all", device) and device != "all":
            continue
        start, end = parse_datetime(b["start"]) if b.get("start") else None, parse_datetime(b["end"]) if b.get("end") else None
        if (start and start > at) or (end and end <= at):
            continue
        out.append(b)
    return out
