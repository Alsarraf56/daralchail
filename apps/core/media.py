"""Serve uploaded product images (MEDIA_ROOT/products/ only) in production.

Small-scale setup: one web instance and the files on its disk. Only image extensions are served, with a
long cache and nosniff; path traversal is refused by django.views.static.serve. Move to object storage or a
CDN when traffic grows (docs/KNOWN_LIMITATIONS.md)."""
from pathlib import Path

from django.conf import settings
from django.http import Http404
from django.views.static import serve

ALLOWED = (".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif")


def product_media(request, path):
    if not path.lower().endswith(ALLOWED) or "/." in "/" + path:
        raise Http404
    resp = serve(request, path, document_root=str(Path(settings.MEDIA_ROOT) / "products"))
    resp["Cache-Control"] = "public, max-age=604800"
    resp["X-Content-Type-Options"] = "nosniff"
    return resp
