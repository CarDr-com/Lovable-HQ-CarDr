"""Iteration 12 — Location Subscription Override (Greer) tests.

Verifies:
  * GET /api/revenue/location-overrides returns seeded Greer override (loc 659, plan 41)
  * Seed is idempotent (only ONE active override per location_id=659, plan_id=41)
  * POST creates new override & DELETE removes it & cache is invalidated
  * GET /api/dashboard/revenue?month=2026-07&partner_id=12 (AAA) contains BOTH
      Greer (loc 659) + Atlanta (loc 661), both plan_id=41, min+usage billing
  * July 2026 AAA: Greer scans=267 rev=$534, Atlanta scans=179 rev=$358, total=$892
  * Aug 2026 AAA: both locations present, total=$560
  * June 2026 AAA (before start_date=2026-07-01): ONLY Atlanta, total=$200
  * Location 661 (Atlanta) never double-billed (present exactly once)
  * MySQL subscription takes precedence when both exist for the same location
"""
import os
import pytest
import requests

BASE_URL = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
ADMIN_EMAIL = "parry@cardr.com"
ADMIN_PASS = "demo123"

GREER_LOC_ID = 659
ATLANTA_LOC_ID = 661
AAA_PARTNER_ID = 12
MIN_USAGE_PLAN_ID = 41
PLAN_NAME = "200 MIN PER MO 2.00 A SCAN"


@pytest.fixture(scope="module")
def token():
    r = requests.post(f"{BASE_URL}/api/auth/login",
                      json={"email": ADMIN_EMAIL, "password": ADMIN_PASS}, timeout=20)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="module")
def auth_headers(token):
    return {"Authorization": f"Bearer {token}"}


# --- Override CRUD -----------------------------------------------------------

class TestOverridesEndpoint:
    def test_list_contains_greer_active(self, auth_headers):
        r = requests.get(f"{BASE_URL}/api/revenue/location-overrides",
                         headers=auth_headers, timeout=20)
        assert r.status_code == 200, r.text
        data = r.json()
        assert "items" in data and isinstance(data["items"], list)
        greer = [d for d in data["items"]
                 if int(d.get("location_id") or 0) == GREER_LOC_ID
                 and int(d.get("plan_id") or 0) == MIN_USAGE_PLAN_ID
                 and d.get("status") == "active"]
        assert len(greer) >= 1, "Greer override missing from list"
        g = greer[0]
        assert int(g["partner_id"]) == AAA_PARTNER_ID
        assert g["plan_name"] == PLAN_NAME
        assert float(g["subscription_price"]) == 200.0
        assert g["start_date"] == "2026-07-01"
        assert g["end_date"] is None
        assert g["status"] == "active"

    def test_seed_is_idempotent(self, auth_headers):
        """Only one active Greer override (plan_id 41, location 659)."""
        r = requests.get(f"{BASE_URL}/api/revenue/location-overrides",
                         headers=auth_headers, timeout=20)
        items = r.json()["items"]
        greer_active = [d for d in items
                        if int(d.get("location_id") or 0) == GREER_LOC_ID
                        and int(d.get("plan_id") or 0) == MIN_USAGE_PLAN_ID
                        and d.get("status") == "active"]
        assert len(greer_active) == 1, f"Expected 1 active Greer override, got {len(greer_active)}"

    def test_create_and_delete_override(self, auth_headers):
        payload = {
            "location_id": 999999,
            "partner_id": AAA_PARTNER_ID,
            "plan_id": MIN_USAGE_PLAN_ID,
            "plan_name": "TEST_ override",
            "subscription_price": 123.45,
            "start_date": "2099-01-01",
            "end_date": None,
            "status": "active",
            "note": "TEST_ pytest",
        }
        c = requests.post(f"{BASE_URL}/api/revenue/location-overrides",
                          headers=auth_headers, json=payload, timeout=20)
        assert c.status_code == 200, c.text
        oid = c.json()["_id"]
        assert isinstance(oid, str) and len(oid) > 0

        # Confirm visible in list
        lst = requests.get(f"{BASE_URL}/api/revenue/location-overrides",
                           headers=auth_headers, timeout=20).json()["items"]
        assert any(d.get("_id") == oid for d in lst)

        d = requests.delete(f"{BASE_URL}/api/revenue/location-overrides/{oid}",
                            headers=auth_headers, timeout=20)
        assert d.status_code == 200, d.text
        assert d.json().get("ok") is True

        # Verify deletion
        lst2 = requests.get(f"{BASE_URL}/api/revenue/location-overrides",
                            headers=auth_headers, timeout=20).json()["items"]
        assert not any(d.get("_id") == oid for d in lst2)

    def test_delete_invalid_id(self, auth_headers):
        r = requests.delete(f"{BASE_URL}/api/revenue/location-overrides/notarealid",
                            headers=auth_headers, timeout=20)
        assert r.status_code == 400

    def test_delete_nonexistent(self, auth_headers):
        r = requests.delete(f"{BASE_URL}/api/revenue/location-overrides/000000000000000000000000",
                            headers=auth_headers, timeout=20)
        assert r.status_code == 404


# --- Revenue integration -----------------------------------------------------

def _fetch_rev(headers, month, partner_id=AAA_PARTNER_ID):
    r = requests.get(
        f"{BASE_URL}/api/dashboard/revenue",
        params={"month": month, "partner_id": partner_id},
        headers=headers, timeout=60,
    )
    assert r.status_code == 200, r.text
    return r.json()


class TestRevenueMerging:
    def test_july_2026_aaa_both_locations(self, auth_headers):
        j = _fetch_rev(auth_headers, "2026-07")
        items = j.get("items", [])
        aaa = [it for it in items if int(it.get("partner_id") or 0) == AAA_PARTNER_ID]
        loc_ids = {int(it.get("location_id") or 0) for it in aaa}
        assert GREER_LOC_ID in loc_ids, f"Greer missing in July 2026 items. loc_ids={loc_ids}"
        assert ATLANTA_LOC_ID in loc_ids, f"Atlanta missing in July 2026 items. loc_ids={loc_ids}"

        greer = [it for it in aaa if int(it["location_id"]) == GREER_LOC_ID]
        atl = [it for it in aaa if int(it["location_id"]) == ATLANTA_LOC_ID]
        assert len(greer) == 1, "Greer appears more than once"
        assert len(atl) == 1, "Atlanta double-billed!"

        g = greer[0]
        a = atl[0]
        # Both must show plan name + $200 min billing_model text
        for it in (g, a):
            assert PLAN_NAME in (it.get("plan") or ""), f"plan text mismatch: {it}"
            assert "$200 min" in (it.get("billing_model") or ""), \
                f"billing_model mismatch: {it.get('billing_model')}"
            assert "$2/scan over" in (it.get("billing_model") or "")
        # Greer must come from override (id starts with 'ov-')
        assert str(g.get("id") or "").startswith("ov-"), f"Greer not from override: id={g.get('id')}"

        # Scans & revenue per spec
        assert int(g.get("scans") or 0) == 267, f"Greer scans={g.get('scans')}"
        assert float(g.get("revenue") or 0) == 534.0, f"Greer rev={g.get('revenue')}"
        assert int(a.get("scans") or 0) == 179, f"Atlanta scans={a.get('scans')}"
        assert float(a.get("revenue") or 0) == 358.0, f"Atlanta rev={a.get('revenue')}"

        # Partner total (may live in summary or computed here)
        aaa_total = round(sum(float(it.get("revenue") or 0) for it in aaa), 2)
        assert aaa_total == 892.0, f"AAA partner total July={aaa_total}"

    def test_aug_2026_aaa_both_locations(self, auth_headers):
        j = _fetch_rev(auth_headers, "2026-08")
        items = j.get("items", [])
        aaa = [it for it in items if int(it.get("partner_id") or 0) == AAA_PARTNER_ID]
        loc_ids = {int(it.get("location_id") or 0) for it in aaa}
        assert GREER_LOC_ID in loc_ids, f"Greer missing in Aug 2026. {loc_ids}"
        assert ATLANTA_LOC_ID in loc_ids, f"Atlanta missing in Aug 2026. {loc_ids}"
        total = round(sum(float(it.get("revenue") or 0) for it in aaa), 2)
        assert total == 560.0, f"AAA Aug total={total}"

    def test_june_2026_aaa_only_atlanta(self, auth_headers):
        """Override start_date=2026-07-01 → June should EXCLUDE Greer."""
        j = _fetch_rev(auth_headers, "2026-06")
        items = j.get("items", [])
        aaa = [it for it in items if int(it.get("partner_id") or 0) == AAA_PARTNER_ID]
        loc_ids = {int(it.get("location_id") or 0) for it in aaa}
        assert GREER_LOC_ID not in loc_ids, \
            f"Greer should NOT appear in June 2026 (before override start). Got {loc_ids}"
        assert ATLANTA_LOC_ID in loc_ids
        total = round(sum(float(it.get("revenue") or 0) for it in aaa), 2)
        assert total == 200.0, f"AAA June total={total}"

    def test_atlanta_not_double_billed(self, auth_headers):
        """Atlanta has a real MySQL subscription — MySQL must take precedence."""
        j = _fetch_rev(auth_headers, "2026-07")
        items = j.get("items", [])
        atl = [it for it in items if int(it.get("location_id") or 0) == ATLANTA_LOC_ID]
        assert len(atl) == 1, f"Atlanta appears {len(atl)} times, expected 1"
        # And it must NOT be flagged as override
        assert str(atl[0].get("id") or "").startswith("ov-") is False


class TestNetRevenueTotals:
    def test_july_summary_includes_greer(self, auth_headers):
        """Summary net_cardr_revenue for partner_id=12 in July should be $892."""
        j = _fetch_rev(auth_headers, "2026-07")
        summary = j.get("summary") or {}
        # Field names have varied — accept a few candidates
        candidates = [
            summary.get("net_cardr_revenue"),
            summary.get("total_revenue"),
            summary.get("gross_revenue"),
            j.get("total_revenue"),
            j.get("net_cardr_revenue"),
        ]
        candidates = [round(float(x), 2) for x in candidates if x is not None]
        assert 892.0 in candidates, \
            f"Expected 892.0 (Greer+Atlanta) in one of summary totals; got {candidates} — summary={summary}"
