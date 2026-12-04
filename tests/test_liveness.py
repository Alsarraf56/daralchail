import pytest


@pytest.mark.django_db
def test_healthz_answers_any_host(client):
    r = client.get("/healthz", HTTP_HOST="10.0.0.7:10000")
    assert r.status_code == 200 and r.content == b"ok"


@pytest.mark.django_db
def test_unknown_host_still_rejected_elsewhere(client):
    assert client.get("/en/", HTTP_HOST="evil.example").status_code == 400
