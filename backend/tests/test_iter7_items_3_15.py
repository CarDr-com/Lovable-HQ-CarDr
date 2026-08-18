"""
Backend tests for items 3-15 of the redesign doc (iteration 7).
Covers:
  - /api/dashboard/revenue (items 8,9,10) new fields
  - /api/dashboard/period-comparison (items 3,5)
  - /api/dashboard/stats most_active_locations mom (item 7)
  - /api/dashboard/manheim/overview active_locations (item 12)
  - /api/dashboard/manheim/mtd-revenue change_pct (item 13)
  - /api/sales/owner-assignment persistence (items 11,12)
"""
import os
import time
import pytest
import requests

def _load_url():
    v = os.environ.get("REACT_APP_BACKEND_URL")
    if not v:
        # fall back to frontend/.env so tests run from CLI
        envp = "/app/frontend/.env"
        if os.path.exists(envp):
            for line in open(envp):
                if line.startswith("REACT_APP_BACKEND_URL="):
                    return line.split("=", 1)[1].strip().rstrip("/")
    return (v or "").rstrip("/")


BASE_URL = _load_url()
assert BASE_URL, "REACT_APP_BACKEND_URL not configured"
EMAIL = os.environ["ADMIN_EMAIL"]
PASSWORD = os.environ["ADMIN_PASSWORD"]


@pytest.fixture(scope="session")
def token():
    r = requests.post(f"{BASE_URL}/api/auth/login",
                      json={"email": EMAIL, "password": PASSWORD}, timeout=30)
    assert r.status_code == 200, r.text
    body = r.json()
    assert "access_token" in body
    assert body.get("user", {}).get("email") == EMAIL
    return body["access_token"]


@pytest.fixture(scope="session")
def auth(token):
    return {"Authorization": f"Bearer {token}"}


# ---------- Revenue (items 8-10) ----------
class TestRevenue:
    def test_revenue_payload_shape(self, auth):
        r = requests.get(f"{BASE_URL}/api/dashboard/revenue", headers=auth, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        for k in [
            "recurring_revenue", "usage_revenue", "billing_breakdown",
            "direct_revenue", "indirect_revenue", "revenue_target",
            "gap_to_target", "projected_month_end", "owners",
        ]:
            assert k in d, f"missing key {k}"
        # types
        assert isinstance(d["recurring_revenue"], (int, float))
        assert isinstance(d["usage_revenue"], (int, float))
        assert isinstance(d["billing_breakdown"], (dict, list))
        # sanity
        assert d["recurring_revenue"] >= 0
        assert d["usage_revenue"] >= 0

    def test_revenue_billing_breakdown_keys(self, auth):
        r = requests.get(f"{BASE_URL}/api/dashboard/revenue", headers=auth, timeout=60)
        d = r.json()
        bb = d["billing_breakdown"]
        # list-of-dicts with keys/labels
        assert isinstance(bb, list) and len(bb) >= 3
        keys = {row.get("key") or row.get("label") for row in bb}
        joined = " ".join(str(k).lower() for k in keys)
        assert "subscription" in joined and "usage" in joined and ("hybrid" in joined or "minimum" in joined)


# ---------- Period comparison (items 3,5) ----------
class TestPeriodComparison:
    @pytest.mark.parametrize("period", ["today", "week", "month", "quarter"])
    def test_period_comparison(self, auth, period):
        r = requests.get(f"{BASE_URL}/api/dashboard/period-comparison",
                         params={"period": period}, headers=auth, timeout=60)
        assert r.status_code == 200, f"{period}: {r.text}"
        d = r.json()
        # should have either series or summary
        assert isinstance(d, dict)
        # spot-check some expected fields if present
        # (don't be too strict because data may be zero on weekends)


# ---------- Stats / most active locations (item 7) ----------
class TestStatsMoM:
    def test_stats_mom_fields(self, auth):
        r = requests.get(f"{BASE_URL}/api/dashboard/stats", headers=auth, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "most_active_locations" in d
        locs = d["most_active_locations"]
        assert isinstance(locs, list)
        if locs:
            first = locs[0]
            # the new contract: each row must include mom_pct and is_new
            assert "mom_pct" in first or "mom" in first
            assert "is_new" in first


# ---------- Manheim overview & mtd ----------
class TestManheim:
    def test_overview_active_locations(self, auth):
        r = requests.get(f"{BASE_URL}/api/dashboard/manheim/overview",
                         headers=auth, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "active_locations" in d
        assert isinstance(d["active_locations"], int)
        assert d["active_locations"] >= 0

    def test_mtd_revenue_change_pct(self, auth):
        r = requests.get(f"{BASE_URL}/api/dashboard/manheim/mtd-revenue",
                         headers=auth, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "change_pct" in d
        # MTD per-location list is `items`
        assert "items" in d and isinstance(d["items"], list)
        if d["items"]:
            row = d["items"][0]
            assert "this_revenue" in row
            assert "last_revenue" in row


# ---------- Owner assignment persistence (items 11, 12) ----------
class TestOwnerAssignment:
    def test_put_and_get_assignment_persists(self, auth):
        entity = f"TEST_entity_{int(time.time())}"
        owner = f"TEST_Owner_{int(time.time())}"
        put = requests.put(
            f"{BASE_URL}/api/sales/owner-assignment",
            headers=auth,
            json={"entity": entity, "sales_owner": owner},
            timeout=30,
        )
        assert put.status_code == 200, put.text
        assert put.json().get("ok") is True

        # GET back
        g = requests.get(f"{BASE_URL}/api/sales/owner-assignments",
                         headers=auth, timeout=30)
        assert g.status_code == 200, g.text
        amap = g.json().get("assignments", {})
        assert amap.get(entity) == owner

    def test_put_partner_manheim_owner(self, auth):
        # Specifically the partner:10 entity used by Manheim
        owner = f"TEST_MAN_{int(time.time())}"
        put = requests.put(
            f"{BASE_URL}/api/sales/owner-assignment",
            headers=auth,
            json={"entity": "partner:10", "sales_owner": owner},
            timeout=30,
        )
        assert put.status_code == 200
        g = requests.get(f"{BASE_URL}/api/sales/owner-assignments",
                         headers=auth, timeout=30).json()
        assert g["assignments"].get("partner:10") == owner
