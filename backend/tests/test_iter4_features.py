"""Iteration 4 - CarDr Scan Intelligence:
- Daily/Monthly trend == TOTAL (APP + SDK), >= APP-only count, matches MySQL TOTAL_FILTER
- Module filter on /api/dashboard/scans (transmission)
- /api/filters returns 'modules' list
- /api/dashboard/scans returns scan_report_url + arbitration_report_url (None when no arbitration)
- Login regression + 401 without token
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
UTC = ZoneInfo("UTC")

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


# --- Daily / Monthly trend TOTAL (APP+SDK) ---
class TestTrendTotalsIncludeSDK:
    def test_daily_trend_total_geq_app_only(self, auth):
        r = requests.get(f"{API}/dashboard/daily-trend", headers=auth, timeout=60)
        assert r.status_code == 200
        rows = r.json()
        assert len(rows) > 0
        # Build map date -> total from API
        api_map = {d["date"]: d["total"] for d in rows}

        # Compute current ET month range in UTC
        now = datetime.now(ET)
        ms_et = datetime(now.year, now.month, 1, tzinfo=ET)
        if now.month == 12:
            me_et = datetime(now.year + 1, 1, 1, tzinfo=ET)
        else:
            me_et = datetime(now.year, now.month + 1, 1, tzinfo=ET)
        ms = ms_et.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        me = me_et.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")

        # MySQL TOTAL = APP (non-demo) + SDK (sdk non-null/!=0)
        total_rows = _mysql(
            """SELECT DATE(CONVERT_TZ(s.created,'+00:00','America/New_York')) d, COUNT(*) c
               FROM scans s WHERE s.is_deleted=0
                 AND ((s.partner_sdk_id IS NOT NULL AND s.partner_sdk_id<>0)
                      OR ((s.partner_sdk_id IS NULL OR s.partner_sdk_id=0) AND s.is_demo_scan=0))
                 AND s.created >= %s AND s.created < %s
               GROUP BY d ORDER BY d""",
            (ms, me),
        )
        # APP-only counts for comparison
        app_rows = _mysql(
            """SELECT DATE(CONVERT_TZ(s.created,'+00:00','America/New_York')) d, COUNT(*) c
               FROM scans s WHERE s.is_deleted=0 AND s.is_demo_scan=0
                 AND (s.partner_sdk_id IS NULL OR s.partner_sdk_id=0)
                 AND s.created >= %s AND s.created < %s
               GROUP BY d ORDER BY d""",
            (ms, me),
        )
        total_map = {r["d"].strftime("%Y-%m-%d"): r["c"] for r in total_rows}
        app_map = {r["d"].strftime("%Y-%m-%d"): r["c"] for r in app_rows}

        # For each api day, api total ~= mysql TOTAL (allow small drift live data)
        # and TOTAL >= APP_only
        checked = 0
        for d, api_total in api_map.items():
            if d in total_map:
                assert abs(api_total - total_map[d]) <= 50, f"day {d}: api={api_total} mysql_total={total_map[d]}"
                assert api_total >= app_map.get(d, 0), f"day {d}: total {api_total} < app {app_map.get(d, 0)}"
                checked += 1
        assert checked > 0, "no days overlapped api vs mysql"

    def test_monthly_trend_total_matches_total_filter(self, auth):
        r = requests.get(f"{API}/dashboard/monthly-trend", headers=auth, timeout=60)
        assert r.status_code == 200
        rows = r.json()
        assert 1 <= len(rows) <= 12

        # Compare current month vs MySQL TOTAL_FILTER
        now = datetime.now(ET)
        ms_et = datetime(now.year, now.month, 1, tzinfo=ET)
        if now.month == 12:
            me_et = datetime(now.year + 1, 1, 1, tzinfo=ET)
        else:
            me_et = datetime(now.year, now.month + 1, 1, tzinfo=ET)
        ms = ms_et.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        me = me_et.astimezone(UTC).strftime("%Y-%m-%d %H:%M:%S")
        total_rows = _mysql(
            """SELECT COUNT(*) c FROM scans s WHERE s.is_deleted=0
                AND ((s.partner_sdk_id IS NOT NULL AND s.partner_sdk_id<>0)
                     OR ((s.partner_sdk_id IS NULL OR s.partner_sdk_id=0) AND s.is_demo_scan=0))
                AND s.created >= %s AND s.created < %s""",
            (ms, me),
        )
        mysql_total = total_rows[0]["c"]
        api_current = next((d["total"] for d in rows if d["month"] == now.strftime("%Y-%m")), None)
        assert api_current is not None, "current month missing in monthly-trend"
        assert abs(api_current - mysql_total) <= 200, f"api={api_current} mysql_total={mysql_total}"


# --- Module filter ---
class TestModuleFilter:
    def test_filters_returns_modules_list(self, auth):
        r = requests.get(f"{API}/filters", headers=auth, timeout=60)
        assert r.status_code == 200
        d = r.json()
        assert "modules" in d
        ids = [m["id"] for m in d["modules"]]
        names = [m["name"].lower() for m in d["modules"]]
        for k in ["transmission", "engine", "abs", "airbag"]:
            assert k in ids, f"module {k} missing"
        assert any("transmission" in n for n in names)
        assert any("engine" in n for n in names)
        assert any("abs" in n or "brake" in n for n in names)

    def test_module_transmission_filters_scans(self, auth):
        # Need a wide range to ensure transmission scans exist
        params = {"from_date": "2026-06-01", "to_date": datetime.now(ET).strftime("%Y-%m-%d")}
        base = requests.get(f"{API}/dashboard/scans", headers=auth, params=params, timeout=90)
        assert base.status_code == 200
        base_total = base.json()["total"]

        params2 = dict(params, module="transmission")
        filt = requests.get(f"{API}/dashboard/scans", headers=auth, params=params2, timeout=90)
        assert filt.status_code == 200
        filt_data = filt.json()
        assert filt_data["total"] > 0, "expected transmission scans > 0"
        assert filt_data["total"] != base_total, "module filter should reduce vs base"
        assert filt_data["total"] <= base_total


# --- Scan report URLs ---
class TestReportLinks:
    def test_scans_include_report_url_fields(self, auth):
        # year range to have results & arbitrations
        params = {"from_date": "2024-01-01", "to_date": "2024-12-31", "page_size": 50}
        r = requests.get(f"{API}/dashboard/scans", headers=auth, params=params, timeout=90)
        assert r.status_code == 200
        items = r.json()["items"]
        assert len(items) > 0
        for it in items:
            assert "scan_report_url" in it
            assert "arbitration_report_url" in it
            assert it["scan_report_url"].startswith("http")
            assert "scan-report/" in it["scan_report_url"]
            assert "token=" in it["scan_report_url"]
            # arbitration is nullable
            if it["arbitration_report_url"] is not None:
                assert "arbitration-report/" in it["arbitration_report_url"]
                assert "token=" in it["arbitration_report_url"]

    def test_some_arbitration_links_present(self, auth):
        # Arbitrations exist 2026-05-25 to 2026-06-24 in this dataset (79 total)
        # Paginate through narrow window until we find one
        params = {"from_date": "2026-05-25", "to_date": "2026-06-24", "page_size": 100}
        any_arb = False
        for pg in range(1, 11):
            r = requests.get(f"{API}/dashboard/scans", headers=auth,
                             params=dict(params, page=pg), timeout=90)
            assert r.status_code == 200
            items = r.json()["items"]
            if not items:
                break
            if any(it["arbitration_report_url"] for it in items):
                any_arb = True
                # validate the URL format
                arb_item = next(it for it in items if it["arbitration_report_url"])
                assert "arbitration-report/" in arb_item["arbitration_report_url"]
                assert "token=" in arb_item["arbitration_report_url"]
                break
        assert any_arb, "expected at least one row with arbitration_report_url in 2026-05-25..06-24 window"


# --- Auth ---
class TestAuth:
    def test_unauth_stats_401(self):
        r = requests.get(f"{API}/dashboard/stats", timeout=15)
        assert r.status_code == 401
