"""CarDr Scan Intelligence - backend API tests (read-only, MySQL-backed)."""
import os
import pytest
import requests

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://obdiq-viewer.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"
ADMIN = {"email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]}


@pytest.fixture(scope="session")
def token():
    r = requests.post(f"{API}/auth/login", json=ADMIN, timeout=20)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def auth(token):
    return {"Authorization": f"Bearer {token}"}


# --- Auth ---
class TestAuth:
    def test_root(self):
        r = requests.get(f"{API}/", timeout=15)
        assert r.status_code == 200
        assert "message" in r.json()

    def test_login_success(self):
        r = requests.post(f"{API}/auth/login", json=ADMIN, timeout=20)
        assert r.status_code == 200
        d = r.json()
        assert d["token_type"] == "bearer"
        assert isinstance(d["access_token"], str) and len(d["access_token"]) > 20
        assert d["user"]["email"] == ADMIN["email"]

    def test_login_invalid(self):
        r = requests.post(f"{API}/auth/login", json={"email": ADMIN["email"], "password": "wrong"}, timeout=20)
        assert r.status_code == 401

    def test_me_requires_auth(self):
        r = requests.get(f"{API}/auth/me", timeout=15)
        assert r.status_code == 401

    def test_me_with_token(self, auth):
        r = requests.get(f"{API}/auth/me", headers=auth, timeout=15)
        assert r.status_code == 200
        assert r.json()["email"] == ADMIN["email"]


# --- Protected endpoints unauthorized ---
class TestUnauthorized:
    @pytest.mark.parametrize("path", [
        "/dashboard/stats", "/dashboard/scans-by-partner",
        "/dashboard/scans-by-location", "/dashboard/scans", "/filters",
    ])
    def test_401_without_token(self, path):
        r = requests.get(f"{API}{path}", timeout=15)
        assert r.status_code == 401


# --- Dashboard endpoints ---
class TestDashboard:
    def test_stats_default_today(self, auth):
        r = requests.get(f"{API}/dashboard/stats", headers=auth, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        for k in ["scans_period", "scans_sdk", "app_plus_sdk", "scans_month",
                  "most_active_locations"]:
            assert k in d
        assert isinstance(d["scans_month"], int) and d["scans_month"] >= 0
        assert isinstance(d["most_active_locations"], list)

    def test_stats_with_range(self, auth):
        params = {"from_date": "2024-01-01", "to_date": "2024-12-31"}
        r = requests.get(f"{API}/dashboard/stats", headers=auth, params=params, timeout=90)
        assert r.status_code == 200
        d = r.json()
        assert d["scans_period"] >= 0
        # most active locations should be populated for a full year
        assert len(d["most_active_locations"]) > 0

    def test_scans_by_partner(self, auth):
        params = {"from_date": "2024-01-01", "to_date": "2024-12-31"}
        r = requests.get(f"{API}/dashboard/scans-by-partner", headers=auth, params=params, timeout=90)
        assert r.status_code == 200
        rows = r.json()
        assert isinstance(rows, list) and len(rows) > 0
        assert "name" in rows[0] and "total" in rows[0]
        assert isinstance(rows[0]["total"], int)

    def test_scans_by_location(self, auth):
        params = {"from_date": "2024-01-01", "to_date": "2024-12-31"}
        r = requests.get(f"{API}/dashboard/scans-by-location", headers=auth, params=params, timeout=90)
        assert r.status_code == 200
        rows = r.json()
        assert isinstance(rows, list) and len(rows) > 0
        assert isinstance(rows[0]["total"], int)

    def test_scans_table_pagination(self, auth):
        params = {"from_date": "2024-01-01", "to_date": "2024-12-31", "page": 1, "page_size": 5}
        r = requests.get(f"{API}/dashboard/scans", headers=auth, params=params, timeout=90)
        assert r.status_code == 200
        d = r.json()
        assert d["page"] == 1 and d["page_size"] == 5
        assert isinstance(d["items"], list) and len(d["items"]) <= 5
        assert d["total"] >= len(d["items"])
        if d["items"]:
            it = d["items"][0]
            for k in ["report_id", "datetime", "vin", "vehicle", "mileage",
                      "username", "location", "partner", "total_codes",
                      "oem_codes", "generic_codes", "code_reset"]:
                assert k in it

    def test_scans_page_2(self, auth):
        params = {"from_date": "2024-01-01", "to_date": "2024-12-31", "page": 2, "page_size": 5}
        r = requests.get(f"{API}/dashboard/scans", headers=auth, params=params, timeout=90)
        assert r.status_code == 200
        assert r.json()["page"] == 2

    def test_scans_search_filter(self, auth):
        params = {"from_date": "2024-01-01", "to_date": "2024-12-31",
                  "search": "TOYOTA", "page": 1, "page_size": 5}
        r = requests.get(f"{API}/dashboard/scans", headers=auth, params=params, timeout=90)
        assert r.status_code == 200


# --- Filters dropdown data ---
class TestFilters:
    def test_filters(self, auth):
        r = requests.get(f"{API}/filters", headers=auth, timeout=60)
        assert r.status_code == 200
        d = r.json()
        for k in ["partners", "accounts", "locations", "users"]:
            assert k in d and isinstance(d[k], list)
        # Expect at least one entry for partners and locations on a live DB
        assert len(d["partners"]) > 0
        assert len(d["locations"]) > 0
        sample = d["partners"][0]
        assert "id" in sample and "name" in sample
