"""Iteration 11 backend regression: DealerLink Historical Invoice + Authoritative Override.

Covers:
- GET /api/reseller/dealerlink/monthly?month=2026-07:
    * summary.invoice_total == summary.gross_revenue (SUM of subscription prices, NO commission deducted)
    * summary.package_summary present with expected shape
    * summary.reconciliation present with all required keys
    * Reconciliation invariant: package_summary_total == customer_rollup_total
- FIXED_PACKAGE named specials (OXMOOR $2200, Lynch $900, Dutch Miller Kia CDJR of Charleston $825):
    * pricing_type=FIXED_PACKAGE, commission_dollars=0, commission_label='FIXED'
    * gross_revenue matches contractual amount
- PUT /api/reseller/dealerlink/authoritative (set/get/clear override)
- After setting authoritative: summary.invoice_total=override, summary.computed_invoice_total=original,
  reconciliation.status='VARIANCE', variance = computed - authoritative
- GET /api/dashboard/revenue?month=2026-07 returns both total_revenue and net_cardr_revenue
"""
import os
import pytest
import requests
from pathlib import Path
from dotenv import load_dotenv

load_dotenv(Path(__file__).resolve().parents[2] / "frontend" / ".env")
load_dotenv(Path(__file__).resolve().parents[1] / ".env")

BASE = os.environ["REACT_APP_BACKEND_URL"].rstrip("/")
EMAIL = os.environ["ADMIN_EMAIL"]
PASS = os.environ["ADMIN_PASSWORD"]

MONTH = "2026-07"


@pytest.fixture(scope="module")
def H():
    r = requests.post(f"{BASE}/api/auth/login", json={"email": EMAIL, "password": PASS}, timeout=30)
    assert r.status_code == 200, r.text
    tok = r.json()["access_token"]
    return {"Authorization": f"Bearer {tok}"}


@pytest.fixture(scope="module", autouse=True)
def _clear_override(H):
    """Ensure override is cleared before AND after this module runs."""
    requests.put(f"{BASE}/api/reseller/dealerlink/authoritative",
                 headers=H, json={"month": MONTH, "authoritative_total": None}, timeout=30)
    yield
    requests.put(f"{BASE}/api/reseller/dealerlink/authoritative",
                 headers=H, json={"month": MONTH, "authoritative_total": None}, timeout=30)


@pytest.fixture(scope="module")
def dl_report(H, _clear_override):
    r = requests.get(f"{BASE}/api/reseller/dealerlink/monthly", params={"month": MONTH},
                     headers=H, timeout=60)
    assert r.status_code == 200, r.text
    return r.json()


# ---------- Invoice / summary structure ----------
class TestSummaryStructure:
    def test_invoice_total_equals_gross(self, dl_report):
        s = dl_report["summary"]
        assert "invoice_total" in s
        assert "gross_revenue" in s
        # Historical invoice = SUM of billing amounts; must equal gross (no commission deducted)
        assert abs(s["invoice_total"] - s["gross_revenue"]) < 0.01, \
            f"invoice_total={s['invoice_total']} != gross_revenue={s['gross_revenue']}"

    def test_invoice_total_positive(self, dl_report):
        assert dl_report["summary"]["invoice_total"] > 0

    def test_package_summary_present(self, dl_report):
        pkg = dl_report["summary"].get("package_summary")
        assert isinstance(pkg, list) and len(pkg) > 0
        for row in pkg:
            assert set(row.keys()) >= {"package", "quantity", "amount"}
            assert isinstance(row["quantity"], int)
            assert isinstance(row["amount"], (int, float))

    def test_reconciliation_keys(self, dl_report):
        recon = dl_report["summary"].get("reconciliation") or {}
        required = {"computed_invoice_total", "package_summary_total",
                    "customer_rollup_total", "authoritative_total", "variance", "status"}
        assert required <= set(recon.keys()), f"missing: {required - set(recon.keys())}"

    def test_reconciliation_invariant_package_eq_customer(self, dl_report):
        recon = dl_report["summary"]["reconciliation"]
        assert abs(recon["package_summary_total"] - recon["customer_rollup_total"]) < 0.01, \
            f"pkg={recon['package_summary_total']} vs cust={recon['customer_rollup_total']}"

    def test_reconciliation_status_ok_without_override(self, dl_report):
        assert dl_report["summary"]["reconciliation"]["status"] == "OK"
        assert dl_report["summary"]["reconciliation"]["authoritative_total"] is None


# ---------- FIXED_PACKAGE named specials ----------
def _find_row(rows, needle):
    n = needle.lower()
    for r in rows:
        if n in (r.get("customer_name") or "").lower():
            return r
    return None


class TestFixedPackageRows:
    def test_oxmoor_fixed_2200(self, dl_report):
        row = _find_row(dl_report["rows"], "oxmoor")
        assert row is not None, "OXMOOR row missing"
        assert row["pricing_type"] == "FIXED_PACKAGE"
        assert abs(row["gross_revenue"] - 2200.0) < 0.01, f"gross={row['gross_revenue']}"
        assert row["commission_dollars"] == 0.0
        assert row["commission_label"] == "FIXED"

    def test_lynch_fixed_900(self, dl_report):
        row = _find_row(dl_report["rows"], "lynch")
        assert row is not None, "Lynch row missing"
        assert row["pricing_type"] == "FIXED_PACKAGE"
        assert abs(row["gross_revenue"] - 900.0) < 0.01, f"gross={row['gross_revenue']}"
        assert row["commission_label"] == "FIXED"

    def test_dutch_miller_fixed_825(self, dl_report):
        row = _find_row(dl_report["rows"], "dutch miller")
        assert row is not None, "Dutch Miller row missing"
        assert row["pricing_type"] == "FIXED_PACKAGE"
        assert abs(row["gross_revenue"] - 825.0) < 0.01, f"gross={row['gross_revenue']}"
        assert row["commission_label"] == "FIXED"


# ---------- Authoritative override ----------
class TestAuthoritativeOverride:
    def test_get_empty_when_unset(self, H):
        r = requests.get(f"{BASE}/api/reseller/dealerlink/authoritative",
                         params={"month": MONTH}, headers=H, timeout=30)
        assert r.status_code == 200
        d = r.json()
        assert d["month"] == MONTH
        assert d["authoritative_total"] is None

    def test_set_override_and_effect(self, H, dl_report):
        computed = dl_report["summary"]["invoice_total"]
        auth_val = 38803.04
        r = requests.put(f"{BASE}/api/reseller/dealerlink/authoritative", headers=H,
                         json={"month": MONTH, "authoritative_total": auth_val,
                               "invoice_number": "INVDL0034"}, timeout=30)
        assert r.status_code == 200, r.text

        # GET now reflects override.
        gr = requests.get(f"{BASE}/api/reseller/dealerlink/authoritative",
                          params={"month": MONTH}, headers=H, timeout=30).json()
        assert abs(gr["authoritative_total"] - auth_val) < 0.01
        assert gr["invoice_number"] == "INVDL0034"

        # Monthly report reflects override.
        mr = requests.get(f"{BASE}/api/reseller/dealerlink/monthly",
                          params={"month": MONTH}, headers=H, timeout=60).json()
        s = mr["summary"]
        assert abs(s["invoice_total"] - auth_val) < 0.01
        assert abs(s["computed_invoice_total"] - computed) < 0.01
        recon = s["reconciliation"]
        assert recon["status"] == "VARIANCE"
        assert abs(recon["authoritative_total"] - auth_val) < 0.01
        assert abs(recon["variance"] - round(computed - auth_val, 2)) < 0.01

    def test_clear_override(self, H):
        r = requests.put(f"{BASE}/api/reseller/dealerlink/authoritative", headers=H,
                         json={"month": MONTH, "authoritative_total": None}, timeout=30)
        assert r.status_code == 200
        assert r.json().get("cleared") is True
        # GET now empty.
        gr = requests.get(f"{BASE}/api/reseller/dealerlink/authoritative",
                          params={"month": MONTH}, headers=H, timeout=30).json()
        assert gr["authoritative_total"] is None
        # Monthly report reverts.
        mr = requests.get(f"{BASE}/api/reseller/dealerlink/monthly",
                          params={"month": MONTH}, headers=H, timeout=60).json()
        assert mr["summary"]["reconciliation"]["status"] == "OK"
        assert mr["summary"]["reconciliation"]["authoritative_total"] is None


# ---------- Dashboard revenue: gross + net fields ----------
class TestDashboardRevenue:
    def test_net_cardr_revenue_field_present(self, H):
        r = requests.get(f"{BASE}/api/dashboard/revenue", params={"month": MONTH},
                         headers=H, timeout=90)
        assert r.status_code == 200, r.text
        d = r.json()
        assert "total_revenue" in d
        assert "net_cardr_revenue" in d
        # Net should be <= gross (commission deducted).
        assert d["net_cardr_revenue"] <= d["total_revenue"] + 0.01
