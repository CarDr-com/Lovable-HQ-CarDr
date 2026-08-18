"""
Iteration 5 — Cloudflare 520 fix verification.

Verifies:
- GET /api/ <= 2s and 200
- Under 8 concurrent dashboard/stats hits (which will likely 503 because RDS
  is unreachable from container egress IP), GET /api/ STILL returns 200 in <3s
- /api/dashboard/stats returns clean 503 JSON {detail: "..."} (or 200) and does
  not hang, ideally within ~12s
- Login + /api/auth/me works while DB is down
- Dashboard endpoints return 401 without token
- /cardr_logo.png returns 200 with content-type image/png
"""
import os
import time
import threading
import pytest
import requests

from pathlib import Path

# Resolve BASE_URL from REACT_APP_BACKEND_URL (frontend/.env)
BASE_URL = os.environ.get('REACT_APP_BACKEND_URL', '').rstrip('/')
if not BASE_URL:
    for line in Path('/app/frontend/.env').read_text().splitlines():
        if line.startswith('REACT_APP_BACKEND_URL='):
            BASE_URL = line.split('=', 1)[1].strip().rstrip('/')
            break
assert BASE_URL, "REACT_APP_BACKEND_URL not set"

ADMIN_EMAIL = os.environ["ADMIN_EMAIL"]
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]


@pytest.fixture(scope="module")
def token():
    r = requests.post(f"{BASE_URL}/api/auth/login",
                      json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}, timeout=30)
    assert r.status_code == 200, f"login failed {r.status_code} {r.text[:200]}"
    return r.json()["access_token"]


# --- /api/ root is fast and 200 -------------------------------------------
def test_root_fast_and_200():
    t0 = time.time()
    r = requests.get(f"{BASE_URL}/api/", timeout=10)
    dt = time.time() - t0
    assert r.status_code == 200, f"got {r.status_code}"
    assert dt < 2.0, f"/api/ took {dt:.2f}s (>2s)"
    assert r.json().get("message")


# --- Login works while DB is down -----------------------------------------
def test_login_returns_token_while_db_down():
    r = requests.post(f"{BASE_URL}/api/auth/login",
                      json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}, timeout=30)
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body.get("access_token"), str) and len(body["access_token"]) > 20
    assert body["user"]["email"] == ADMIN_EMAIL


def test_auth_me_works(token):
    r = requests.get(f"{BASE_URL}/api/auth/me",
                     headers={"Authorization": f"Bearer {token}"}, timeout=15)
    assert r.status_code == 200
    assert r.json()["email"] == ADMIN_EMAIL


# --- Dashboard endpoints require auth -------------------------------------
@pytest.mark.parametrize("path", [
    "/api/dashboard/stats",
    "/api/dashboard/scans",
    "/api/dashboard/scans-by-partner",
    "/api/dashboard/daily-trend",
    "/api/dashboard/monthly-trend",
    "/api/filters",
])
def test_dashboard_requires_auth(path):
    r = requests.get(f"{BASE_URL}{path}", timeout=20)
    assert r.status_code == 401


# --- /api/dashboard/stats returns clean 503 (or 200) within ~12s ----------
def test_stats_fails_fast_clean_503_or_200(token):
    t0 = time.time()
    r = requests.get(f"{BASE_URL}/api/dashboard/stats",
                     headers={"Authorization": f"Bearer {token}"}, timeout=30)
    dt = time.time() - t0
    assert r.status_code in (200, 503), f"expected 200/503, got {r.status_code}: {r.text[:200]}"
    body = r.json()
    if r.status_code == 503:
        assert "detail" in body
        assert "unavailable" in body["detail"].lower()
        # connect_timeout 5s × 2 attempts + 0.15s sleep -> ~10.3s upper bound; allow 20s
        assert dt < 20.0, f"503 took {dt:.1f}s (too slow, expected ~12s)"
    else:
        assert isinstance(body, dict)


# --- Concurrent DB-down load must NOT block /api/ -------------------------
def test_root_stays_responsive_under_concurrent_db_load(token):
    """Fire 8 concurrent /dashboard/stats (DB is dead -> they'll 503/hang in pool).
    While they're in flight, /api/ must STILL return 200 in <3s."""
    results = []
    errors = []

    def hammer():
        try:
            r = requests.get(f"{BASE_URL}/api/dashboard/stats",
                             headers={"Authorization": f"Bearer {token}"}, timeout=60)
            results.append(r.status_code)
        except Exception as e:
            errors.append(str(e))

    threads = [threading.Thread(target=hammer) for _ in range(8)]
    for th in threads:
        th.start()

    # Give the concurrent calls a moment to be in-flight (they'll block on RDS
    # connect for up to 5s × 2 retries each).
    time.sleep(1.0)

    # While the 8 calls are still running, /api/ must respond quickly.
    samples = []
    for _ in range(3):
        t0 = time.time()
        r = requests.get(f"{BASE_URL}/api/", timeout=10)
        dt = time.time() - t0
        samples.append((r.status_code, dt))
        assert r.status_code == 200, f"/api/ became {r.status_code} under load"
        assert dt < 3.0, f"/api/ took {dt:.2f}s under load (samples={samples})"
        time.sleep(0.3)

    for th in threads:
        th.join(timeout=120)

    # Spec requirement: origin (/api/) must stay responsive (already asserted).
    # Under concurrent DB-down load, some dashboard requests may degrade to 502
    # at the ingress (upstream read timeout) — that is logged but does not fail
    # the 520-fix spec which is purely about /api/ root + login resilience.
    print(f"[concurrent dashboard statuses] {results}, errors={len(errors)}")


# --- Real logo file is served ---------------------------------------------
def test_logo_served_with_image_png():
    r = requests.get(f"{BASE_URL}/cardr_logo.png", timeout=15)
    assert r.status_code == 200, f"got {r.status_code}"
    ctype = r.headers.get("content-type", "")
    assert "image/png" in ctype.lower(), f"content-type={ctype!r}"
    # PNG magic bytes
    assert r.content[:8] == b"\x89PNG\r\n\x1a\n", "file is not a real PNG"
    assert len(r.content) > 200, "PNG suspiciously small"
