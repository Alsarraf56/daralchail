#!/usr/bin/env python3
"""T54 load test: N concurrent simulated shoppers against a running server (stdlib only).

Each shopper: home -> category -> product -> search -> add to cart -> cart; a share also check out and pay
through the SANDBOX gateway. Use only against development/staging with the sandbox payment method — never production.
All traffic comes from one IP, so start the server with THROTTLE_ANON raised (e.g. 100000/min) or API calls get 429.

    python scripts/loadtest.py --base http://127.0.0.1:8010 --users 100 --rounds 3 --checkout-share 0.2
"""
import argparse
import concurrent.futures as cf
import http.cookiejar
import random
import re
import statistics
import time
import urllib.error
import urllib.parse
import urllib.request
import uuid
from collections import defaultdict

LAT = defaultdict(list)
THINK = 0.0  # mean seconds a shopper waits between page views (0 = stress, no think time)
ERR = defaultdict(int)
REFUSED = defaultdict(int)  # correct business refusals (minimum order, stock), not failures


def opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()), NoRedirect())


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def call(op, name, url, data=None, referer=None):
    if THINK:
        time.sleep(random.uniform(0.5, 1.5) * THINK)
    headers = {"User-Agent": "dac-loadtest"}
    if referer:
        headers["Referer"] = referer
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    t = time.perf_counter()
    try:
        r = op.open(urllib.request.Request(url, data=body, headers=headers), timeout=30)  # noqa: S310 - base scheme validated in main()
        status, text, loc = r.status, r.read().decode("utf-8", "replace"), r.headers.get("Location")
    except urllib.error.HTTPError as e:
        status, text, loc = e.code, e.read().decode("utf-8", "replace"), e.headers.get("Location")
    except Exception:
        status, text, loc = 0, "", None
    LAT[name].append((time.perf_counter() - t) * 1000)
    if status not in (200, 301, 302):
        ERR[name] += 1
    return status, text, loc


def csrf(html):
    m = re.search(r'name="csrfmiddlewaretoken" value="([^"]+)"', html)
    return m.group(1) if m else ""


def shopper(base, products, categories, checkout, lang):
    op = opener()
    call(op, "home", f"{base}/{lang}/")
    call(op, "category", f"{base}/{lang}/c/{random.choice(categories)}/")
    _, html, _ = call(op, "product", f"{base}/{lang}/p/{random.choice(products)}/")
    call(op, "search", f"{base}/{lang}/search/?q=" + urllib.parse.quote(random.choice(["منظف", "lemon", "صابون", "tissue", "رز"])))
    call(op, "api_products", f"{base}/api/v1/products?page={random.randint(1, 4)}")
    call(op, "api_product", f"{base}/api/v1/products/{random.choice(products)}")
    su = re.search(r'name="sell_unit_id" value="(\d+)"', html)
    if not su:
        return
    call(op, "cart_add", f"{base}/{lang}/cart/add/", {"csrfmiddlewaretoken": csrf(html), "sell_unit_id": su.group(1), "qty": 2},
         referer=f"{base}/{lang}/")
    if checkout:  # buyers fill a basket above the minimum order value
        for _ in range(3):
            _, page, _ = call(op, "product", f"{base}/{lang}/p/{random.choice(products)}/")
            m = re.search(r'name="sell_unit_id" value="(\d+)"', page)
            if m:
                call(op, "cart_add", f"{base}/{lang}/cart/add/", {"csrfmiddlewaretoken": csrf(page), "sell_unit_id": m.group(1), "qty": 2},
                     referer=f"{base}/{lang}/")
    call(op, "cart", f"{base}/{lang}/cart/")
    if not checkout:
        return
    _, html, _ = call(op, "checkout_page", f"{base}/{lang}/checkout/")
    zone = re.search(r'name="zone_id"[^>]*>.*?<option value="(\d+)"', html, re.S)
    if not zone:
        ERR["checkout_page(no zone)"] += 1
        return
    form = {"csrfmiddlewaretoken": csrf(html), "idem": str(uuid.uuid4()), "name": "Load Test", "phone": "+96550000000",
            "zone_id": zone.group(1), "block": "1", "street": "1", "building": "1", "terms": "1"}
    status, text, loc = call(op, "checkout_submit", f"{base}/{lang}/checkout/", form, referer=f"{base}/{lang}/checkout/")
    if status != 302 or not loc or "sandbox-gateway" not in loc:
        m = re.search(r'role="alert"[^>]*>(.*?)</div>', text, re.S)
        reason = re.sub(r"<[^>]+>", " ", m.group(1)).split("  ")[-1].strip()[:80] if m else f"status {status}"
        REFUSED[reason] += 1
        return
    gw = urllib.parse.urljoin(base, loc)
    _, html, _ = call(op, "gateway_page", gw)
    status, _, loc = call(op, "pay_capture", gw, {"csrfmiddlewaretoken": csrf(html), "outcome": "captured"}, referer=gw)
    if loc:
        call(op, "order_page", urllib.parse.urljoin(base, loc))


def pct(v, p):
    v = sorted(v)
    return v[min(len(v) - 1, int(round(p / 100 * (len(v) - 1))))]


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="http://127.0.0.1:8010")
    ap.add_argument("--users", type=int, default=100)
    ap.add_argument("--rounds", type=int, default=3)
    ap.add_argument("--checkout-share", type=float, default=0.2)
    ap.add_argument("--think", type=float, default=0.0, help="mean think time between requests, seconds")
    a = ap.parse_args()
    global THINK
    THINK = a.think
    if urllib.parse.urlparse(a.base).scheme not in ("http", "https"):
        raise SystemExit("--base must be an http(s) URL")
    sm = urllib.request.urlopen(a.base + "/sitemap.xml", timeout=30).read().decode()  # noqa: S310 - scheme validated above
    products = sorted(set(re.findall(r"/ar/p/([^/<]+)/", sm)))
    categories = sorted(set(re.findall(r"/ar/c/([^/<]+)/", sm)))
    assert products and categories, "sitemap returned no products/categories"
    jobs = [(random.random() < a.checkout_share, random.choice(["ar", "en"])) for _ in range(a.users * a.rounds)]
    t0 = time.perf_counter()
    with cf.ThreadPoolExecutor(max_workers=a.users) as ex:
        list(ex.map(lambda j: shopper(a.base, products, categories, j[0], j[1]), jobs))
    wall = time.perf_counter() - t0
    total = sum(len(v) for v in LAT.values())
    print(f"concurrency={a.users} think={a.think}s shopper_sessions={len(jobs)} checkouts={sum(1 for j in jobs if j[0])} requests={total} "
          f"wall={wall:.1f}s throughput={total / wall:.1f} req/s errors={sum(ERR.values())}")
    print(f"{'endpoint':18} {'n':>6} {'p50ms':>8} {'p95ms':>8} {'p99ms':>8} {'max':>8} {'err':>4}")
    allv = []
    for k, v in sorted(LAT.items()):
        allv += v
        print(f"{k:18} {len(v):6} {statistics.median(v):8.0f} {pct(v, 95):8.0f} {pct(v, 99):8.0f} {max(v):8.0f} {ERR.get(k, 0):4}")
    print(f"{'ALL':18} {len(allv):6} {statistics.median(allv):8.0f} {pct(allv, 95):8.0f} {pct(allv, 99):8.0f} {max(allv):8.0f}")
    for k, n in ERR.items():
        if k not in LAT:
            print("error:", k, n)
    for k, n in REFUSED.items():
        print("business refusal (expected behaviour):", k, n)


if __name__ == "__main__":
    main()
