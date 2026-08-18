"""Iteration 10 backend regression: Adapter (hardware) Inventory feature.

Covers:
- CRUD on /api/revenue/adapters (create, list, update, delete)
- 400/404 guards (invalid ObjectId, missing id, invalid entity_type, non-existent entity_id)
- /api/dashboard/revenue: hardware_revenue + hardware breakdown tile + is_adapter items,
  total_revenue delta = qty*price, subscribed_locations NOT inflated
- /api/dashboard/revenue/trend monthly + yearly fold in adapter revenue
- Regression: baseline totals restored after cleanup (no residue)
"""
import os
import time
import pytest
import requests
from pathlib import Path
from dotenv import load_dotenv

# Frontend .env has REACT_APP_BACKEND_URL; backend .env has admin creds.
load_dotenv(Path(__file__).resolve().parents[2] / "frontend" / ".env")
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
EMAIL = os.environ["ADMIN_EMAIL"]
PASS = os.environ["ADMIN_PASSWORD"]


# ---------- fixtures ----------
@pytest.fixture(scope="module")
def token():
    r = requests.post(f"{BASE}/api/auth/login", json={"email": EMAIL, "password": PASS}, timeout=30)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def H(token):
    return {"Authorization": f"Bearer {token}"}


@pytest.fixture(scope="module")
def current_month(H):
    r = requests.get(f"{BASE}/api/dashboard/revenue/options", headers=H, timeout=30)
    assert r.status_code == 200, r.text
    months = r.json()["months"]
    assert months, "no months in options"
    # months[0] is 'current month' per agent context
    return months[0]["value"] if isinstance(months[0], dict) else months[0]


@pytest.fixture(scope="module")
def a_location_id(H):
    r = requests.get(f"{BASE}/api/filters", headers=H, timeout=30)
    assert r.status_code == 200
    locs = r.json()["locations"]
    assert locs
    return locs[0]["id"]


@pytest.fixture(scope="module")
def an_account_id(H):
    r = requests.get(f"{BASE}/api/filters", headers=H, timeout=30)
    assert r.status_code == 200
    accts = r.json()["accounts"]
    assert accts
    return accts[0]["id"]


# ---------- baseline capture + residue guard ----------
_CREATED = []  # ids to cleanup at end


@pytest.fixture(scope="module", autouse=True)
def cleanup(H):
    yield
    for _id in _CREATED:
        requests.delete(f"{BASE}/api/revenue/adapters/{_id}", headers=H, timeout=20)


# ---------- tests ----------
class TestAdapterCRUD:
    def test_options_month_shape(self, current_month):
        assert isinstance(current_month, str) and len(current_month) == 7 and current_month[4] == "-"

    def test_create_adapter_location(self, H, current_month, a_location_id):
        payload = {
            "month": current_month, "entity_type": "location", "entity_id": a_location_id,
            "quantity": 3, "unit_price": 129.5, "note": "TEST_iter10",
        }
        r = requests.post(f"{BASE}/api/revenue/adapters", json=payload, headers=H, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["quantity"] == 3
        assert d["unit_price"] == 129.5
        assert d["revenue"] == round(3 * 129.5, 2)
        assert d["entity_type"] == "location"
        assert d["entity_id"] == a_location_id
        assert d["entity_name"]  # resolved from MySQL
        assert d["month"] == current_month
        assert "id" in d
        _CREATED.append(d["id"])

    def test_list_adapters_for_month(self, H, current_month):
        r = requests.get(f"{BASE}/api/revenue/adapters?month={current_month}", headers=H, timeout=30)
        assert r.status_code == 200
        items = r.json()["items"]
        assert any(it["id"] in _CREATED for it in items)

    def test_update_adapter_switches_type_to_account(self, H, current_month, an_account_id):
        assert _CREATED, "prior create test must have run"
        aid = _CREATED[0]
        payload = {
            "month": current_month, "entity_type": "account", "entity_id": an_account_id,
            "quantity": 5, "unit_price": 200.0, "note": "TEST_iter10_updated",
        }
        r = requests.put(f"{BASE}/api/revenue/adapters/{aid}", json=payload, headers=H, timeout=30)
        assert r.status_code == 200, r.text
        d = r.json()
        assert d["entity_type"] == "account"
        assert d["entity_id"] == an_account_id
        assert d["revenue"] == 1000.0
        assert d["entity_name"]  # resolved from accounts table
        # Adapter tagged to an account has no partner (only locations carry partner_id)
        assert d.get("partner_name") in (None, "", "Direct")

    def test_delete_missing_returns_404(self, H):
        # valid ObjectId hex but not present
        r = requests.delete(f"{BASE}/api/revenue/adapters/507f1f77bcf86cd799439011", headers=H, timeout=20)
        assert r.status_code == 404

    def test_delete_invalid_objectid_returns_400(self, H):
        r = requests.delete(f"{BASE}/api/revenue/adapters/not-an-id", headers=H, timeout=20)
        assert r.status_code == 400

    def test_create_invalid_entity_type_returns_400(self, H, current_month, a_location_id):
        r = requests.post(f"{BASE}/api/revenue/adapters", json={
            "month": current_month, "entity_type": "partner", "entity_id": a_location_id,
            "quantity": 1, "unit_price": 10.0,
        }, headers=H, timeout=20)
        assert r.status_code == 400

    def test_create_missing_entity_returns_404(self, H, current_month):
        r = requests.post(f"{BASE}/api/revenue/adapters", json={
            "month": current_month, "entity_type": "location", "entity_id": 999999999,
            "quantity": 1, "unit_price": 10.0,
        }, headers=H, timeout=20)
        assert r.status_code == 404


class TestRevenuePayloadIntegration:
    def test_revenue_reflects_adapter_delta_and_restores(self, H, current_month, a_location_id):
        # 1) Baseline
        r0 = requests.get(f"{BASE}/api/dashboard/revenue?month={current_month}", headers=H, timeout=60)
        assert r0.status_code == 200
        b = r0.json()
        base_total = b["total_revenue"]
        base_hw = b.get("hardware_revenue", 0)
        base_locs = b["subscribed_locations"]
        # billing_breakdown must include the hardware tile
        keys = {t["key"] for t in b["billing_breakdown"]}
        assert "hardware" in keys

        # 2) Insert adapter
        qty, price = 4, 75.25
        expected = round(qty * price, 2)
        r1 = requests.post(f"{BASE}/api/revenue/adapters", json={
            "month": current_month, "entity_type": "location", "entity_id": a_location_id,
            "quantity": qty, "unit_price": price, "note": "TEST_iter10_delta",
        }, headers=H, timeout=30)
        assert r1.status_code == 200
        aid = r1.json()["id"]
        _CREATED.append(aid)

        # 3) Verify total increases by exactly qty*price
        r2 = requests.get(f"{BASE}/api/dashboard/revenue?month={current_month}", headers=H, timeout=60)
        assert r2.status_code == 200
        after = r2.json()
        assert round(after["total_revenue"] - base_total, 2) == expected, \
            f"expected delta {expected}, got {after['total_revenue']-base_total}"
        assert round(after["hardware_revenue"] - base_hw, 2) == expected
        # subscribed_locations count must NOT be inflated by adapter rows
        assert after["subscribed_locations"] == base_locs
        # hardware tile updated
        hw_tile = next(t for t in after["billing_breakdown"] if t["key"] == "hardware")
        assert round(hw_tile["value"] - next(t for t in b["billing_breakdown"] if t["key"] == "hardware")["value"], 2) == expected
        # adapter row present in items with is_adapter true + plan label
        adapter_rows = [it for it in after["items"] if it.get("is_adapter")]
        assert any(it["id"] == f"adapter:{aid}" and it["plan"] == "Hardware / Adapter" for it in adapter_rows)

        # 4) Delete and verify baseline restored
        rd = requests.delete(f"{BASE}/api/revenue/adapters/{aid}", headers=H, timeout=20)
        assert rd.status_code == 200
        _CREATED.remove(aid)
        r3 = requests.get(f"{BASE}/api/dashboard/revenue?month={current_month}", headers=H, timeout=60)
        assert r3.status_code == 200
        restored = r3.json()
        assert round(restored["total_revenue"] - base_total, 2) == 0.0
        assert round(restored["hardware_revenue"] - base_hw, 2) == 0.0


class TestRevenueTrend:
    def test_trend_monthly_includes_adapter(self, H, current_month, a_location_id):
        year = int(current_month.split("-")[0])
        # baseline monthly point
        r0 = requests.get(f"{BASE}/api/dashboard/revenue/trend?mode=monthly&year={year}", headers=H, timeout=60)
        assert r0.status_code == 200
        pts0 = r0.json()["points"]
        # find point for current month
        def _pt(pts):
            for p in pts:
                # label is month abbr; use position instead via index of month number
                pass
            return pts  # not used
        month_idx = int(current_month.split("-")[1]) - 1
        base_val = pts0[month_idx]["revenue"]

        # insert 2 x $50 = 100
        r1 = requests.post(f"{BASE}/api/revenue/adapters", json={
            "month": current_month, "entity_type": "location", "entity_id": a_location_id,
            "quantity": 2, "unit_price": 50.0, "note": "TEST_iter10_trend",
        }, headers=H, timeout=30)
        assert r1.status_code == 200
        aid = r1.json()["id"]
        _CREATED.append(aid)

        r2 = requests.get(f"{BASE}/api/dashboard/revenue/trend?mode=monthly&year={year}", headers=H, timeout=60)
        assert r2.status_code == 200
        pts2 = r2.json()["points"]
        after_val = pts2[month_idx]["revenue"]
        assert round(after_val - base_val, 2) == 100.0, f"monthly trend delta {after_val-base_val}"

        # yearly mode also includes it
        ry = requests.get(f"{BASE}/api/dashboard/revenue/trend?mode=yearly", headers=H, timeout=60)
        assert ry.status_code == 200
        ypts = ry.json()["points"]
        year_pt = next(p for p in ypts if p["label"] == str(year))
        assert year_pt["revenue"] >= after_val  # yearly total contains monthly

        # cleanup
        rd = requests.delete(f"{BASE}/api/revenue/adapters/{aid}", headers=H, timeout=20)
        assert rd.status_code == 200
        _CREATED.remove(aid)

        # after cleanup, adapter no longer contributes; allow tiny live MySQL scan drift
        # on the current month by asserting the drop is >= ~100 (the adapter amount) minus drift tolerance.
        r3 = requests.get(f"{BASE}/api/dashboard/revenue/trend?mode=monthly&year={year}", headers=H, timeout=60)
        pts3 = r3.json()["points"]
        drop = after_val - pts3[month_idx]["revenue"]
        # Adapter contribution removed → trend should drop by ~100, allowing live scan accrual (drift can be positive)
        assert drop >= 95.0, f"adapter not fully removed from trend: drop={drop}"
        # And the residual delta vs baseline should be tiny (< $50) — pure live scan drift
        residual = pts3[month_idx]["revenue"] - base_val
        assert abs(residual) < 50.0, f"unexpected residual after cleanup: {residual}"
