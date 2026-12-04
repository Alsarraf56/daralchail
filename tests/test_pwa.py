import json

import pytest


@pytest.mark.django_db
def test_manifest_is_valid_json_with_icons(client):
    r = client.get("/manifest.webmanifest")
    assert r.status_code == 200 and r["Content-Type"].startswith("application/manifest+json")
    m = json.loads(r.content)
    assert m["display"] == "standalone" and m["start_url"].startswith("/")
    assert {i["sizes"] for i in m["icons"]} >= {"192x192", "512x512"}


@pytest.mark.django_db
def test_service_worker_served_from_root_and_never_caches_private_pages(client):
    r = client.get("/sw.js")
    assert r.status_code == 200 and r["Service-Worker-Allowed"] == "/" and r["Cache-Control"] == "no-cache"
    body = r.content.decode()
    for private in ("admin-panel", "checkout", "account", "order", "invoice", "api"):
        assert private in body  # listed in the PRIVATE network-only pattern


@pytest.mark.django_db
def test_offline_page_and_head_tags(client):
    assert client.get("/offline.html").status_code == 200
    html = client.get("/en/").content.decode()
    assert 'rel="manifest"' in html and "apple-touch-icon" in html and "data-install" in html
