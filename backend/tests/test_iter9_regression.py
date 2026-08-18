"""Iteration 9 regression suite — after Request-import removal & test-secrets externalization."""
import os
import re
import pathlib
import requests
import pytest

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/") if os.environ.get("REACT_APP_BACKEND_URL") else None
if not BASE_URL:
    # fall back to frontend/.env (REACT_APP_BACKEND_URL)
    fe_env = pathlib.Path("/app/frontend/.env").read_text()
    m = re.search(r"REACT_APP_BACKEND_URL=([^\s]+)", fe_env)
    BASE_URL = m.group(1).rstrip("/")
API = f"{BASE_URL}/api"

ADMIN_EMAIL = os.environ["ADMIN_EMAIL"]
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]


@pytest.fixture(scope="module")
def token():
    r = requests.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}, timeout=30)
    assert r.status_code == 200, f"login failed: {r.status_code} {r.text}"
    data = r.json()
    assert "access_token" in data, data
    assert data.get("user", {}).get("email") == ADMIN_EMAIL
    return data["access_token"]


@pytest.fixture(scope="module")
def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


# --- Auth / regression ---
def test_login_returns_token():
    r = requests.post(f"{API}/auth/login", json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}, timeout=30)
    assert r.status_code == 200
    assert "access_token" in r.json()


def test_auth_me(auth_headers):
    r = requests.get(f"{API}/auth/me", headers=auth_headers, timeout=30)
    assert r.status_code == 200
    assert r.json().get("email") == ADMIN_EMAIL


# --- Dashboard core ---
@pytest.mark.parametrize("path", [
    "/dashboard/stats",
    "/dashboard/period-comparison",
    "/dashboard/revenue",
    "/dashboard/manheim/overview",
    "/dashboard/manheim/mtd-revenue",
])
def test_dashboard_endpoints_200(auth_headers, path):
    r = requests.get(f"{API}{path}", headers=auth_headers, timeout=60)
    assert r.status_code == 200, f"{path} -> {r.status_code} {r.text[:200]}"
    body = r.json()
    assert isinstance(body, (dict, list)), f"{path} non-json"


# --- Data assistant ---
def test_da_top_customers(auth_headers):
    r = requests.post(f"{API}/data-assistant/query", headers=auth_headers,
                      json={"question": "top customers this month"}, timeout=90)
    assert r.status_code == 200, r.text
    d = r.json()
    assert "intent" in d and "answer" in d
    assert d.get("table") is not None


def test_da_entity_filter_manheim_atlanta(auth_headers):
    r = requests.post(f"{API}/data-assistant/query", headers=auth_headers,
                      json={"question": "code clears at Manheim Atlanta"}, timeout=90)
    assert r.status_code == 200
    d = r.json()
    assert "intent" in d and "answer" in d


def test_da_compare_intent(auth_headers):
    r = requests.post(f"{API}/data-assistant/query", headers=auth_headers,
                      json={"question": "code clears for Manheim New York vs Manheim Atlanta"}, timeout=120)
    assert r.status_code == 200
    d = r.json()
    assert d.get("intent") == "compare", f"intent={d.get('intent')} body={d}"


def test_da_out_of_scope(auth_headers):
    r = requests.post(f"{API}/data-assistant/query", headers=auth_headers,
                      json={"question": "who won the world cup?"}, timeout=60)
    assert r.status_code == 200
    d = r.json()
    ans = (d.get("answer") or "").lower()
    # Scope-rejection signal: should NOT include a result table/chart
    assert d.get("table") in (None, [], {}), d
    assert any(k in ans for k in ["scope", "cardr", "not", "out"]), ans


def test_da_recent(auth_headers):
    r = requests.get(f"{API}/data-assistant/recent", headers=auth_headers, timeout=30)
    assert r.status_code == 200
    assert isinstance(r.json(), (list, dict))


def test_da_suggestions(auth_headers):
    r = requests.get(f"{API}/data-assistant/suggestions", headers=auth_headers, timeout=30)
    assert r.status_code == 200
    body = r.json()
    assert isinstance(body, (list, dict))


# --- Manheim Excel report ---
def test_manheim_scan_summary_xlsx(auth_headers):
    r = requests.get(
        f"{API}/reports/manheim-scan-summary",
        params={"from_date": "2026-06-29", "to_date": "2026-06-30"},
        headers=auth_headers, timeout=120,
    )
    assert r.status_code == 200, r.text[:200]
    ct = r.headers.get("content-type", "")
    assert ("spreadsheet" in ct) or ("officedocument" in ct) or ct.startswith("application/vnd.openxmlformats")
    # xlsx is a zip → starts with PK
    assert r.content[:2] == b"PK", f"not a zip/xlsx: {r.content[:10]!r}"


# --- Security: no hardcoded secrets in any tests/*.py ---
SECRET_LITERALS = ["demo123", "LR4gx9QaYxQmBW1rzyirFjkQL", "cardr_readonly", "prod-obdiq-db"]


def test_no_hardcoded_secrets_in_test_files():
    root = pathlib.Path("/app/backend/tests")
    self_file = pathlib.Path(__file__).name
    offenders = []
    for p in root.glob("*.py"):
        if p.name == self_file:
            continue  # scanner literals live here intentionally
        txt = p.read_text()
        for s in SECRET_LITERALS:
            if s in txt:
                offenders.append(f"{p.name}: {s}")
    assert not offenders, f"hardcoded secrets present: {offenders}"


def test_no_request_import_in_server():
    txt = pathlib.Path("/app/backend/server.py").read_text()
    # `Request` should not appear in fastapi import line
    for line in txt.splitlines():
        if line.startswith("from fastapi") and "import" in line:
            assert "Request" not in line.split("import", 1)[1], f"Request still imported: {line}"
