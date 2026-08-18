"""CarDr Scan Intelligence - new feature tests (Jan 2026):
- /api/dashboard/stats new shape (scans_month, most_active_locations w/ id)
- /api/dashboard/daily-trend
- /api/dashboard/monthly-trend
- Regression: scans table works with location_id filter (the 404 bug fix)
- Cross-check scans_month against direct MySQL.
"""
import os
import pymysql
import pytest
import requests
from datetime import datetime
from zoneinfo import ZoneInfo

BASE_URL = os.environ.get("REACT_APP_BACKEND_URL", "https://obdiq-viewer.preview.emergentagent.com").rstrip("/")
API = f"{BASE_URL}/api"
ADMIN = {"email": os.environ["ADMIN_EMAIL"], "password": os.environ["ADMIN_PASSWORD"]}
ET = ZoneInfo("America/New_York")

from conftest import mysql_cfg
MYSQL_CFG = mysql_cfg()


def _mysql(sql, params=None):
    cnx = pymysql.connect(**MYSQL_CFG)
    try:
        with cnx.cursor() as cur:
            cur.execute(sql, params or ())
            return cur.fetchall()
    finally:
        cnx.close()


@pytest.fixture(scope="session")
def token():
    r = requests.post(f"{API}/auth/login", json=ADMIN, timeout=20)
    assert r.status_code == 200, r.text
    return r.json()["access_token"]


@pytest.fixture(scope="session")
def auth(token):
    return {"Authorization": f"Bearer {token}"}


# --- Stats new shape ---
class TestStatsNewShape:
    def test_stats_has_new_fields_only(self, auth):
        r = requests.get(f"{API}/dashboard/stats", headers=auth, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        for k in ["scans_period", "scans_sdk", "app_plus_sdk", "scans_month", "most_active_locations"]:
            assert k in d, f"missing field {k}"
        # Removed fields must no longer be present
        for gone in ["scans_total", "cars_with_code_resets", "codes_detected"]:
            assert gone not in d, f"deprecated field {gone} still in payload"

    def test_most_active_locations_top10(self, auth):
        # use a full year so locations are non-empty
        params = {"from_date": "2024-01-01", "to_date": "2024-12-31"}
        r = requests.get(f"{API}/dashboard/stats", headers=auth, params=params, timeout=90)
        assert r.status_code == 200
        locs = r.json()["most_active_locations"]
        assert isinstance(locs, list)
        assert 0 < len(locs) <= 10
        # ordered descending by total
        totals = [l["total"] for l in locs]
        assert totals == sorted(totals, reverse=True)
        # each entry has id, name, total
        for l in locs:
            assert "id" in l and "name" in l and "total" in l
            assert isinstance(l["total"], int)

    def test_scans_month_matches_mysql(self, auth):
        r = requests.get(f"{API}/dashboard/stats", headers=auth, timeout=60)
        assert r.status_code == 200
        api_month = r.json()["scans_month"]

        now = datetime.now(ET)
        month_start_et = datetime(now.year, now.month, 1, tzinfo=ET)
        # next month start
        if now.month == 12:
            next_start_et = datetime(now.year + 1, 1, 1, tzinfo=ET)
        else:
            next_start_et = datetime(now.year, now.month + 1, 1, tzinfo=ET)
        ms_utc = month_start_et.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%d %H:%M:%S")
        me_utc = next_start_et.astimezone(ZoneInfo("UTC")).strftime("%Y-%m-%d %H:%M:%S")
        rows = _mysql(
            """SELECT COUNT(*) c FROM scans s
               WHERE s.is_deleted=0 AND s.is_demo_scan=0 AND s.partner_sdk_id IS NULL
                 AND s.created >= %s AND s.created < %s""",
            (ms_utc, me_utc),
        )
        mysql_month = rows[0]["c"]
        # data is live, allow drift
        assert abs(api_month - mysql_month) <= 100, f"api={api_month} mysql={mysql_month}"
        assert api_month > 0


# --- Daily trend ---
class TestDailyTrend:
    def test_daily_trend_shape(self, auth):
        r = requests.get(f"{API}/dashboard/daily-trend", headers=auth, timeout=60)
        assert r.status_code == 200, r.text
        data = r.json()
        assert isinstance(data, list) and len(data) > 0
        for item in data:
            assert set(["date", "label", "total"]).issubset(item.keys())
            assert isinstance(item["total"], int) and item["total"] >= 0
        # dates within current ET month
        now = datetime.now(ET)
        expected_prefix = now.strftime("%Y-%m")
        for item in data:
            assert item["date"].startswith(expected_prefix), f"{item['date']} not in {expected_prefix}"

    def test_daily_trend_location_filter(self, auth):
        # pick top location
        stats = requests.get(f"{API}/dashboard/stats", headers=auth, timeout=60).json()
        if not stats["most_active_locations"]:
            pytest.skip("no locations")
        loc_id = stats["most_active_locations"][0]["id"]
        r = requests.get(f"{API}/dashboard/daily-trend", headers=auth,
                         params={"location_id": loc_id}, timeout=60)
        assert r.status_code == 200
        data = r.json()
        assert isinstance(data, list)


# --- Monthly trend ---
class TestMonthlyTrend:
    def test_monthly_trend_shape(self, auth):
        r = requests.get(f"{API}/dashboard/monthly-trend", headers=auth, timeout=60)
        assert r.status_code == 200, r.text
        data = r.json()
        assert isinstance(data, list) and 1 <= len(data) <= 12
        # ascending order
        months = [d["month"] for d in data]
        assert months == sorted(months), f"not ascending: {months}"
        for item in data:
            assert set(["month", "label", "total"]).issubset(item.keys())
            assert isinstance(item["total"], int) and item["total"] > 0


# --- Regression: scans endpoint w/ location filter (the 404 bug fix) ---
class TestScansLocationFilter:
    def test_scans_default(self, auth):
        r = requests.get(f"{API}/dashboard/scans", headers=auth, timeout=60)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "total" in d and "items" in d

    def test_scans_with_location_filter_returns_rows(self, auth):
        # use a year range to guarantee rows exist for top location
        params = {"from_date": "2024-01-01", "to_date": "2024-12-31"}
        stats = requests.get(f"{API}/dashboard/stats", headers=auth,
                             params=params, timeout=90).json()
        assert len(stats["most_active_locations"]) > 0
        loc = stats["most_active_locations"][0]
        params["location_id"] = loc["id"]
        r = requests.get(f"{API}/dashboard/scans", headers=auth, params=params, timeout=90)
        assert r.status_code == 200, r.text  # bug was 404
        d = r.json()
        assert d["total"] > 0, "expected non-zero scans for top location"
        # row's location should match
        if d["items"]:
            # location names should equal (allow case)
            row_loc = (d["items"][0]["location"] or "").strip().lower()
            top_loc = (loc["name"] or "").strip().lower()
            assert row_loc == top_loc, f"row_loc={row_loc} top_loc={top_loc}"

    def test_scans_unauth(self):
        r = requests.get(f"{API}/dashboard/scans", timeout=15)
        assert r.status_code == 401
