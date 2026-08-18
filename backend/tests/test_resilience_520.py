"""
Backend resilience tests for the Cloudflare 520 fix.

Goal: backend must ALWAYS boot and respond.
- /api/ returns 200
- Auth (Mongo-backed) returns 200 even if MySQL is unreachable
- Dashboard endpoints (MySQL-backed) degrade gracefully to HTTP 503
  with a clean JSON body when RDS is unreachable; or 200 if whitelisted.
- Dashboard endpoints return 401 without a Bearer token.
"""

import os
import time
import pytest
import requests

BASE_URL = os.environ['REACT_APP_BACKEND_URL'].rstrip('/') if os.environ.get('REACT_APP_BACKEND_URL') else None
if BASE_URL is None:
    # fallback to frontend .env file
    from pathlib import Path
    env = Path('/app/frontend/.env').read_text()
    for line in env.splitlines():
        if line.startswith('REACT_APP_BACKEND_URL='):
            BASE_URL = line.split('=', 1)[1].strip().rstrip('/')
            break

assert BASE_URL, "REACT_APP_BACKEND_URL not set"

ADMIN_EMAIL = os.environ["ADMIN_EMAIL"]
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]


@pytest.fixture(scope="module")
def session():
    s = requests.Session()
    s.headers.update({"Content-Type": "application/json"})
    return s


@pytest.fixture(scope="module")
def token(session):
    r = session.post(f"{BASE_URL}/api/auth/login",
                     json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
                     timeout=30)
    assert r.status_code == 200, f"login failed: {r.status_code} {r.text[:200]}"
    return r.json()["access_token"]


# --- Backend boots ---------------------------------------------------------
def test_root_returns_200(session):
    """The FastAPI app must boot and serve /api/ even if MySQL is down."""
    r = session.get(f"{BASE_URL}/api/", timeout=15)
    assert r.status_code == 200, f"got {r.status_code}: {r.text[:200]}"
    body = r.json()
    assert "message" in body


# --- Auth (Mongo only) -----------------------------------------------------
def test_login_success(session):
    r = session.post(f"{BASE_URL}/api/auth/login",
                     json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD},
                     timeout=30)
    assert r.status_code == 200
    data = r.json()
    assert "access_token" in data and isinstance(data["access_token"], str) and len(data["access_token"]) > 20
    assert data.get("token_type") == "bearer"
    assert data["user"]["email"] == ADMIN_EMAIL


def test_login_invalid(session):
    r = session.post(f"{BASE_URL}/api/auth/login",
                     json={"email": ADMIN_EMAIL, "password": "wrong"},
                     timeout=30)
    assert r.status_code == 401


def test_me_with_token(session, token):
    r = session.get(f"{BASE_URL}/api/auth/me",
                    headers={"Authorization": f"Bearer {token}"}, timeout=15)
    assert r.status_code == 200
    body = r.json()
    assert body["email"] == ADMIN_EMAIL


# --- Auth enforced on dashboard endpoints ---------------------------------
DASHBOARD_PATHS = [
    "/api/dashboard/stats",
    "/api/dashboard/scans",
    "/api/dashboard/scans-by-partner",
    "/api/dashboard/daily-trend",
    "/api/dashboard/monthly-trend",
    "/api/filters",
]


@pytest.mark.parametrize("path", DASHBOARD_PATHS)
def test_dashboard_requires_auth(session, path):
    r = session.get(f"{BASE_URL}{path}", timeout=20)
    assert r.status_code == 401, f"{path} should require auth, got {r.status_code}"


# --- Graceful degradation: 503 clean JSON (or 200 if RDS reachable) -------
@pytest.mark.parametrize("path", DASHBOARD_PATHS)
def test_dashboard_degrades_gracefully(session, token, path):
    """Either 200 with JSON (RDS up) or clean 503 JSON (RDS unreachable).
    Must NOT 500, must NOT hang, must NOT drop the connection."""
    start = time.time()
    try:
        r = session.get(f"{BASE_URL}{path}",
                        headers={"Authorization": f"Bearer {token}"},
                        timeout=90)
    except requests.exceptions.RequestException as e:
        pytest.fail(f"{path} dropped/hung connection: {e}")
    elapsed = time.time() - start

    assert r.status_code in (200, 503), (
        f"{path} returned {r.status_code} (expected 200 or 503). "
        f"Body: {r.text[:300]}"
    )
    # Must be JSON either way
    try:
        body = r.json()
    except Exception:
        pytest.fail(f"{path} response is not JSON. status={r.status_code} body={r.text[:300]}")

    if r.status_code == 503:
        assert "detail" in body
        assert "unavailable" in body["detail"].lower() or "database" in body["detail"].lower(), \
            f"503 detail unexpected: {body}"
        # 503 should come back reasonably quickly (one retry + connect_timeout 25s + 0.4s)
        # Allow generous bound; just ensure it didn't hang for >90s
        assert elapsed < 90, f"{path} took {elapsed:.1f}s — too slow"
    else:
        # 200: just sanity check it's JSON (list or dict)
        assert isinstance(body, (list, dict))
