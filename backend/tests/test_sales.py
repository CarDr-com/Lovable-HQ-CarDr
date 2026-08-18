"""Backend tests for the new SALES tab endpoints."""
import os
import pytest
import requests
from datetime import datetime

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://obdiq-viewer.preview.emergentagent.com").rstrip("/")
ADMIN_EMAIL = os.environ["ADMIN_EMAIL"]
ADMIN_PASSWORD = os.environ["ADMIN_PASSWORD"]


@pytest.fixture(scope="module")
def token():
    r = requests.post(f"{BASE_URL}/api/auth/login",
                      json={"email": ADMIN_EMAIL, "password": ADMIN_PASSWORD}, timeout=20)
    assert r.status_code == 200, f"Login failed: {r.status_code} {r.text}"
    data = r.json()
    assert "access_token" in data
    return data["access_token"]


@pytest.fixture
def auth_headers(token):
    return {"Authorization": f"Bearer {token}", "Content-Type": "application/json"}


@pytest.fixture
def current_month():
    n = datetime.utcnow()
    return f"{n.year}-{n.month:02d}"


# --- /api/sales/overview ---
class TestSalesOverview:
    def test_overview_returns_structure(self, auth_headers, current_month):
        r = requests.get(f"{BASE_URL}/api/sales/overview",
                         params={"month": current_month}, headers=auth_headers, timeout=30)
        assert r.status_code == 200, r.text
        body = r.json()
        for key in ("month", "month_label", "targets", "metrics", "demo", "pipeline", "owners", "statuses"):
            assert key in body, f"Missing key {key}"
        # metrics shape
        for k in ("scan_revenue", "code_clear_revenue", "arbitration_revenue", "total_scans"):
            assert k in body["metrics"], f"metrics.{k} missing"
        # demo shape
        for k in ("demo_scans_mtd", "demo_account_count", "converted_count", "conversion_rate", "accounts"):
            assert k in body["demo"], f"demo.{k} missing"
        assert isinstance(body["demo"]["accounts"], list)
        assert isinstance(body["owners"], list) and len(body["owners"]) > 0
        assert isinstance(body["statuses"], list) and "Converted" in body["statuses"]

    def test_overview_requires_auth(self, current_month):
        r = requests.get(f"{BASE_URL}/api/sales/overview",
                         params={"month": current_month}, timeout=20)
        assert r.status_code in (401, 403)


# --- /api/sales/targets ---
class TestSalesTargets:
    def test_save_and_persist_targets(self, auth_headers, current_month):
        payload = {
            "total_scans_target": 1234,
            "revenue_target": 55555,
            "code_clear_revenue_target": 777,
            "arbitration_revenue_target": 888,
            "cold_scan_revenue_target": 999,
        }
        r = requests.put(f"{BASE_URL}/api/sales/targets",
                         params={"month": current_month}, json=payload, headers=auth_headers, timeout=20)
        assert r.status_code == 200, r.text
        assert r.json().get("ok") is True
        # GET to verify persistence
        r2 = requests.get(f"{BASE_URL}/api/sales/overview",
                          params={"month": current_month}, headers=auth_headers, timeout=20)
        assert r2.status_code == 200
        t = r2.json()["targets"]
        for k, v in payload.items():
            assert t[k] == v, f"{k} expected {v} got {t.get(k)}"


# --- /api/sales/owners ---
class TestSalesOwners:
    def test_get_owners_has_defaults(self, auth_headers):
        r = requests.get(f"{BASE_URL}/api/sales/owners", headers=auth_headers, timeout=20)
        assert r.status_code == 200
        owners = r.json().get("owners", [])
        # At least one of the hardcoded defaults should be present
        assert any(d in owners for d in ("Doug", "Natasha", "Greg", "Other"))

    def test_add_owner_persists(self, auth_headers):
        new_name = f"TEST_Owner_{int(datetime.utcnow().timestamp())}"
        r = requests.post(f"{BASE_URL}/api/sales/owners",
                          json={"name": new_name}, headers=auth_headers, timeout=20)
        assert r.status_code == 200, r.text
        owners = r.json().get("owners", [])
        assert new_name in owners
        # Verify via GET
        r2 = requests.get(f"{BASE_URL}/api/sales/owners", headers=auth_headers, timeout=20)
        assert new_name in r2.json().get("owners", [])


# --- /api/sales/account-meta/{id} ---
class TestAccountMeta:
    def test_update_account_meta_and_pipeline_promotion(self, auth_headers, current_month):
        # Find a demo account from overview
        r = requests.get(f"{BASE_URL}/api/sales/overview",
                         params={"month": current_month}, headers=auth_headers, timeout=30)
        assert r.status_code == 200
        accounts = r.json()["demo"]["accounts"]
        if not accounts:
            pytest.skip("No demo accounts available")
        acct = accounts[0]
        aid = acct["id"]

        # Update status + owner + target_scans
        payload = {"status": "Trial", "sales_owner": "Doug", "target_scans": 50}
        r2 = requests.put(f"{BASE_URL}/api/sales/account-meta/{aid}",
                          json=payload, headers=auth_headers, timeout=20)
        assert r2.status_code == 200, r2.text
        assert r2.json().get("ok") is True

        # Verify via fresh overview
        r3 = requests.get(f"{BASE_URL}/api/sales/overview",
                          params={"month": current_month}, headers=auth_headers, timeout=30)
        body = r3.json()
        match = next((a for a in body["demo"]["accounts"] if a["id"] == aid), None)
        assert match is not None
        assert match["status"] == "Trial"
        assert match["owner"] == "Doug"
        assert match["target_scans"] == 50
        # Pipeline promotion
        pipeline_ids = [p["id"] for p in body["pipeline"]]
        assert aid in pipeline_ids, "Account with target_scans>0 should appear in pipeline"

        # Cleanup: revert target_scans to 0 so account leaves pipeline
        requests.put(f"{BASE_URL}/api/sales/account-meta/{aid}",
                     json={"status": "Demo", "target_scans": 0}, headers=auth_headers, timeout=20)
