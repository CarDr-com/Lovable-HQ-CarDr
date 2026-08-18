"""DealersLink reseller billing routes and helpers.

Extracted from server.py to keep server.py under 4k lines. DealersLink is an
INDIRECT / RESELLER channel: gross sales go through DealersLink, CarDr owes them
a tiered commission on 100-scan-equivalent accounts, and the primary CarDr revenue
KPI reports NET (gross − commission).

This module deliberately does **not** import from `server` at the top level to
avoid circular-import issues; instead it lazily grabs the shared infrastructure
(db, fetch_all, fetch_one, get_current_user, run_in_threadpool, _month_bounds,
REV_SUB_FILTER, DEALERSLINK_PARTNER_ID) from `server` inside each function.
"""
from __future__ import annotations
import calendar
import logging
import re
from datetime import date, datetime, timezone
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field


logger = logging.getLogger(__name__)

# ---------------------------------------------------------------------------
# Constants
# ---------------------------------------------------------------------------
# Default DealersLink reseller commission tiers (100-scan account-equivalents).
# Stored/overridable in MongoDB collection `reseller_commissions`.
DEFAULT_DEALERLINK_TIERS = [
    {"min_accounts": 1,  "max_accounts": 20, "rate": 0.20},
    {"min_accounts": 21, "max_accounts": 50, "rate": 0.25},
    {"min_accounts": 51, "max_accounts": None, "rate": 0.30},
]
DEALERLINK_RESELLER_ID = "dealerlink"


# ---------------------------------------------------------------------------
# Lazy access to `server` module dependencies (avoids circular imports).
# ---------------------------------------------------------------------------
def _srv():
    """Return the `server` module. Imported lazily so this file can be imported
    from server.py without triggering a circular-import failure at load time."""
    import server  # noqa: PLC0415 — intentional lazy import
    return server


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
async def _dealerlink_tiers():
    """Return the configured DealersLink commission tiers (or defaults)."""
    db = _srv().db
    doc = await db.reseller_commissions.find_one({"_id": DEALERLINK_RESELLER_ID})
    tiers = (doc or {}).get("tiers") or DEFAULT_DEALERLINK_TIERS
    return [
        {"min_accounts": int(t["min_accounts"]),
         "max_accounts": int(t["max_accounts"]) if t.get("max_accounts") not in (None, "", 0) else None,
         "rate": float(t["rate"])} for t in tiers
    ]


def _pick_tier(account_equivalents, tiers):
    """Return the tier dict whose [min_accounts, max_accounts] contains the
    given account-equivalent count. If none matches (e.g. zero accounts), returns
    the lowest-tier row so a reasonable rate is still applied at the boundary."""
    ae = round(float(account_equivalents or 0), 4)
    sorted_tiers = sorted(tiers, key=lambda t: t["min_accounts"])
    for t in sorted_tiers:
        lo, hi = t["min_accounts"], t["max_accounts"]
        if ae >= lo and (hi is None or ae <= hi):
            return t
    return sorted_tiers[0] if sorted_tiers else {"min_accounts": 0, "max_accounts": None, "rate": 0.0}


async def _plan_scan_map():
    """Return dict{plan_id: included_scans}. Editable via /reseller/plan-scans."""
    db = _srv().db
    doc = await db.plan_scan_map.find_one({"_id": "plan_scan_map"})
    return {int(p["plan_id"]): int(p.get("included_scans") or 0) for p in (doc or {}).get("plans", [])}


def _special_active_in_month(special, month):
    """True if this special-pricing row is active during the given YYYY-MM month."""
    if not special.get("active", True):
        return False
    m_first = f"{month}-01"
    y, mo = (int(x) for x in month.split("-")[:2])
    last_day = calendar.monthrange(y, mo)[1]
    m_last = f"{month}-{last_day:02d}"
    eff = special.get("effective_date")
    exp = special.get("expiration_date")
    if eff and eff > m_last:
        return False
    if exp and exp < m_first:
        return False
    return True


def _special_gross(special, actual_scans):
    """Compute gross revenue for a special account row given its pricing type."""
    ptype = (special.get("pricing_type") or "").upper()
    if ptype == "FIXED_PACKAGE":
        return round(float(special.get("fixed_package_price") or 0), 2)
    if ptype == "SPECIAL_PER_SCAN":
        # If actual scans are known, use them; otherwise fall back to expected volume.
        price = float(special.get("price_per_scan") or 0)
        included = int(special.get("included_scans") or 0)
        billable = actual_scans if actual_scans and actual_scans > 0 else included
        return round(billable * price, 2)
    if ptype == "PER_SCAN_UNCAPPED":
        return round((actual_scans or 0) * float(special.get("price_per_scan") or 0), 2)
    return 0.0


def _special_included_scans(special):
    """Active subscription scans a special contributes toward the 100-scan equivalent.
    When `fixed_account_count` is set the special contributes that × 100 scans (so the
    AE calc yields the fixed count exactly), overriding the raw `included_scans`."""
    fac = special.get("fixed_account_count")
    if fac is not None:
        return int(round(float(fac) * 100))
    return int(special.get("included_scans") or 0)


def _special_account_equivalent(special):
    """Return the account-equivalent this special contributes. `fixed_account_count`
    overrides the derived-from-scans calculation."""
    fac = special.get("fixed_account_count")
    if fac is not None:
        return round(float(fac), 4)
    return round(int(special.get("included_scans") or 0) / 100.0, 4)


async def _fetch_dealerlink_specials(active_only=True):
    """Load DealersLink special-account pricing rows from Mongo."""
    db = _srv().db
    q = {"reseller_id": DEALERLINK_RESELLER_ID}
    if active_only:
        q["active"] = True
    return [d async for d in db.special_account_pricing.find(q).limit(10000)]


def _scans_by_location_month(loc_ids, scan_start, scan_end):
    """Count non-demo scans per location for a month window. Returns {loc_id: count}."""
    if not loc_ids:
        return {}
    fetch_all = _srv().fetch_all
    ph = ",".join(["%s"] * len(loc_ids))
    rows = fetch_all(
        f"""SELECT s.location_id, COUNT(*) c FROM scans s
            WHERE s.is_deleted=0 AND s.is_demo_scan=0 AND s.location_id IN ({ph})
              AND s.created >= %s AND s.created < %s GROUP BY s.location_id""",
        list(loc_ids) + [scan_start, scan_end],
    )
    return {r["location_id"]: int(r["c"]) for r in rows}


def _ae_from_subscription_price(price):
    """Return (account_equivalent, package_size_scans) for a DealerLink subscription
    based on its monthly price. Per updated DealerLink billing spec:
      • $499/mo  → 100-scan package → 1.00 AE
      • $249/mo  →  50-scan package → 0.50 AE
      • $109/mo  →  25-scan package → 0.25 AE
    Prices are matched loosely (±$5) to tolerate minor pricing changes."""
    p = round(float(price or 0), 2)
    price_ae_map = [
        (499.0, 1.00, 100),
        (249.0, 0.50, 50),
        (109.0, 0.25, 25),
    ]
    for canonical, ae, pkg in price_ae_map:
        if abs(p - canonical) <= 5:
            return round(ae, 4), pkg
    # Fallback for unknown prices — derive linearly against $499/100-scan reference.
    if p > 0:
        derived_scans = round(p / 4.99)  # $4.99 per scan reference
        return round(derived_scans / 100.0, 4), derived_scans
    return 0.0, 0


def _slabs_for(total_ae, tiers):
    """Return the slab distribution across [0, total_ae] for the tier schedule.
    Each slab: {min_ae, max_ae, ae, rate}. Used for the invoice summary table.
    """
    if total_ae <= 0 or not tiers:
        return []
    sorted_tiers = sorted(tiers, key=lambda t: t["min_accounts"])
    slabs = []
    consumed = 0.0
    remaining = float(total_ae)
    for t in sorted_tiers:
        if remaining <= 0:
            break
        lo = float(t["min_accounts"]) - 1
        hi_val = t.get("max_accounts")
        hi = float(hi_val) if hi_val not in (None, "", 0) else None
        cap_hi = hi if hi is not None else consumed + remaining
        capacity = max(0.0, min(cap_hi - max(lo, consumed), remaining))
        if capacity <= 0:
            continue
        slabs.append({
            "min_ae": int(lo) + 1,
            "max_ae": int(hi) if hi is not None else None,
            "ae": round(capacity, 4),
            "rate": float(t["rate"]),
        })
        consumed += capacity
        remaining -= capacity
    return slabs


def _row_progressive_segments(start_ae, row_ae, tiers):
    """Segments a customer's AE window occupies across tiers. Returns
    [{ae, rate, tier_min, tier_max}, ...] — 2 entries for a boundary-crossing row."""
    if row_ae <= 0:
        return []
    sorted_tiers = sorted(tiers, key=lambda t: t["min_accounts"])
    segments = []
    pos = float(start_ae)
    end = pos + float(row_ae)
    for t in sorted_tiers:
        lo = float(t["min_accounts"]) - 1
        hi_val = t.get("max_accounts")
        hi = float(hi_val) if hi_val not in (None, "", 0) else float("inf")
        seg_start = max(pos, lo)
        seg_end = min(end, hi)
        if seg_end > seg_start:
            segments.append({
                "ae": round(seg_end - seg_start, 4),
                "rate": float(t["rate"]),
                "tier_min": int(lo) + 1,
                "tier_max": int(hi) if hi != float("inf") else None,
            })
    return segments


def _tier_index_for_rate(rate, tiers):
    """1-indexed tier number for a rate — used for display grouping."""
    sorted_tiers = sorted(tiers, key=lambda t: t["min_accounts"])
    for i, t in enumerate(sorted_tiers, start=1):
        if abs(float(t["rate"]) - float(rate)) < 1e-9:
            return i
    return len(sorted_tiers)


def _apply_progressive_commission_to_rows(rows, tiers):
    """Tier-by-tier progressive commission allocation.

    Ordering: FIXED_PACKAGE rows first (deterministic by customer_name), then
    STANDARD rows by ascending customer_id. Cumulative AE walks the tier schedule
    and each row's commission is computed on the exact slab(s) its AE window
    occupies. Boundary-crossing rows are SPLIT.

    Fixed packages contribute AE toward cumulative volume (pushing standard subs
    into higher slabs) but themselves get $0 commission and label "FIXED".

    Mutates rows in place; returns (ordered_rows, total_commission_dollars).
    """
    def _sort_key(r):
        is_fixed = (r.get("pricing_type") or "").upper() == "FIXED_PACKAGE"
        return (0 if is_fixed else 1,
                (r.get("customer_name") or "").lower() if is_fixed else "",
                int(r.get("customer_id") or 0) if not is_fixed else 0)

    ordered = sorted(rows, key=_sort_key)
    cumulative = 0.0
    total_commission = 0.0
    for r in ordered:
        ae = float(r.get("account_equivalent") or 0)
        is_fixed = (r.get("pricing_type") or "").upper() == "FIXED_PACKAGE"
        r["ae_start"] = round(cumulative, 4)
        r["ae_end"] = round(cumulative + ae, 4)

        if is_fixed:
            r["commission_segments"] = [{
                "ae": ae, "rate": None,
                "tier_min": None, "tier_max": None,
                "commission": 0.0, "revenue_share": 0.0,
                "label": "FIXED",
            }]
            r["commission_rate"] = None
            r["commission_label"] = "FIXED"
            r["commission_dollars"] = 0.0
            r["is_split"] = False
            r["tier_index"] = 0
            r["net_cardr_revenue"] = round(r["gross_revenue"], 2)
            r["amount_due_cardr"] = round(r["gross_revenue"], 2)
            cumulative += ae
            continue

        segments = _row_progressive_segments(cumulative, ae, tiers)
        gross = float(r["gross_revenue"] or 0)
        rev_per_ae = gross / ae if ae > 0 else 0
        row_commission = 0.0
        for seg in segments:
            seg_rev = round(seg["ae"] * rev_per_ae, 4)
            seg_commission = round(seg_rev * seg["rate"], 2)
            seg["revenue_share"] = round(seg_rev, 2)
            seg["commission"] = seg_commission
            row_commission += seg_commission
        row_commission = round(row_commission, 2)

        r["commission_segments"] = segments
        r["commission_dollars"] = row_commission
        r["net_cardr_revenue"] = round(gross - row_commission, 2)
        r["amount_due_cardr"] = r["net_cardr_revenue"]
        r["is_split"] = len(segments) > 1
        if r["is_split"]:
            r["commission_rate"] = None
            r["commission_label"] = " / ".join(
                f"{int(s['rate'] * 100)}%" for s in segments) + " Split"
            primary = max(segments, key=lambda s: s["ae"])
            r["tier_index"] = _tier_index_for_rate(primary["rate"], tiers)
        elif segments:
            r["commission_rate"] = segments[0]["rate"]
            r["commission_label"] = f"{int(segments[0]['rate'] * 100)}%"
            r["tier_index"] = _tier_index_for_rate(segments[0]["rate"], tiers)
        else:
            r["commission_rate"] = 0.0
            r["commission_label"] = "0%"
            r["tier_index"] = 1
        total_commission += row_commission
        cumulative += ae

    return ordered, round(total_commission, 2)


def _build_dealerlink_report(month, tiers, plan_map, specials):
    """Build the DealersLink monthly billing report + summary totals for `month`.

    Commission logic (per updated DealerLink billing spec):
      • Standard subscription AE is derived from the subscription price/package —
        $499 → 1.00 AE, $249 → 0.50 AE, $109 → 0.25 AE (NOT from actual scans).
      • Every account (standard OR FIXED_PACKAGE) contributes its AE to the aggregate
        volume, which determines the progressive slab distribution.
      • Progressive slabs: first 20 AE @ 20%, next 30 AE @ 25%, remaining AE @ 30%.
      • The blended progressive rate is applied only to STANDARD gross revenue.
      • FIXED_PACKAGE accounts are passed through 100% (no commission deducted).
      • Total Due CarDr = STANDARD_NET (gross − commission) + FIXED_PACKAGE_REVENUE.

    Returns a dict with `rows`, `summary`, `tier_used`, `tiers`, `specials_used`.
    """
    srv = _srv()
    fetch_all = srv.fetch_all
    first, last, scan_start, scan_end = srv._month_bounds(month)

    # 1) Pull DealersLink subscriptions active in the month (from MySQL, read-only).
    sub_rows = fetch_all(
        f"""SELECT s.id sub_id, s.location_id, s.plan_id, s.plan_name,
                   s.subscription_price, s.renew_date,
                   COALESCE(NULLIF(l.dba_name,''), l.legal_name, CONCAT('#', s.location_id)) loc_name
            FROM subscriptions s JOIN locations l ON s.location_id=l.id
            WHERE {srv.REV_SUB_FILTER}
              AND s.partner_id=%s
              AND s.start_date <= %s AND (s.renew_date IS NULL OR s.renew_date >= %s)""",
        [srv.DEALERSLINK_PARTNER_ID, last, first],
    )

    # 2) Count actual scans per location in the month.
    loc_ids = [r["location_id"] for r in sub_rows if r["location_id"]]
    special_loc_ids = [int(s["customer_id"]) for s in specials
                       if _special_active_in_month(s, month) and s.get("customer_id")]
    scan_counts = _scans_by_location_month(list(set(loc_ids + special_loc_ids)), scan_start, scan_end)

    # 3) Bucket specials by customer_id (may or may not match a DealersLink subscription).
    active_specials = [s for s in specials if _special_active_in_month(s, month)]
    specials_by_cust = {int(s["customer_id"]): s for s in active_specials if s.get("customer_id")}

    rows = []
    used_special_ids = set()
    for r in sub_rows:
        loc_id = r["location_id"]
        actual = int(scan_counts.get(loc_id, 0))
        special = specials_by_cust.get(loc_id)
        if special:
            used_special_ids.add(str(special.get("_id")))
            gross = _special_gross(special, actual)
            pricing_type = special.get("pricing_type", "SPECIAL")
            package_size = int(special.get("included_scans") or 0)
            active_sub_scans = _special_included_scans(special)
            account_equiv = _special_account_equivalent(special)
            # Named accounts with a fixed_account_count are already NET of DealersLink
            # commission — CarDr keeps the full amount. Force commission = 0 unless the
            # admin explicitly configured a non-null commission_override.
            explicit_override = special.get("commission_override")
            if explicit_override is not None:
                commission_override = explicit_override
            elif special.get("fixed_account_count") is not None:
                commission_override = 0.0
            else:
                commission_override = None
            special_flag = True
            note = special.get("notes") or ""
        else:
            gross = round(float(r["subscription_price"] or 0), 2)
            pricing_type = "SUBSCRIPTION"
            # AE + package size derived from subscription price ($499/$249/$109).
            account_equiv, package_size = _ae_from_subscription_price(gross)
            # Also try plan_scan_map as a hint if price mapping returned zero.
            if package_size == 0:
                plan_included = plan_map.get(int(r["plan_id"] or 0), 0)
                package_size = plan_included
                account_equiv = round(plan_included / 100.0, 4)
            active_sub_scans = package_size
            commission_override = None
            special_flag = False
            note = r.get("plan_name") or ""
        rows.append({
            "customer_id": loc_id,
            "customer_name": r["loc_name"],
            "sales_channel": "DealersLink",
            "pricing_type": pricing_type,
            "package_size": package_size,
            "actual_scans": actual,
            "active_sub_scans": active_sub_scans,
            "account_equivalent": account_equiv,
            "gross_revenue": gross,
            "commission_override": commission_override,
            "special_flag": special_flag,
            "note": note,
            "plan_id": r["plan_id"],
        })

    # 4) Include specials whose customer_id has no DealersLink subscription (e.g. Oxmoor).
    for s in active_specials:
        cid = int(s["customer_id"]) if s.get("customer_id") else None
        if cid is None or cid in specials_by_cust and str(s.get("_id")) in used_special_ids:
            continue
        if cid is not None and any(r["customer_id"] == cid for r in rows):
            continue
        actual = int(scan_counts.get(cid, 0)) if cid else 0
        gross = _special_gross(s, actual)
        # Same NET-of-commission rule for virtual specials.
        _override = s.get("commission_override")
        if _override is None and s.get("fixed_account_count") is not None:
            _override = 0.0
        rows.append({
            "customer_id": cid,
            "customer_name": s.get("customer_name") or f"#{cid or '—'}",
            "sales_channel": "DealersLink",
            "pricing_type": s.get("pricing_type") or "SPECIAL",
            "package_size": int(s.get("included_scans") or 0),
            "actual_scans": actual,
            "active_sub_scans": _special_included_scans(s),
            "account_equivalent": _special_account_equivalent(s),
            "gross_revenue": gross,
            "commission_override": _override,
            "special_flag": True,
            "note": s.get("notes") or "",
            "plan_id": None,
        })

    # 5) Aggregate account-equivalents (standard + fixed).
    total_ae = round(sum(r["account_equivalent"] for r in rows), 4)
    standard_ae = round(sum(r["account_equivalent"] for r in rows
                            if (r.get("pricing_type") or "").upper() != "FIXED_PACKAGE"), 4)
    fixed_ae = round(total_ae - standard_ae, 4)

    # 6) Progressive commission — TIER-BY-TIER per-row allocation. Order rows
    #    deterministically (fixed first, then standard by customer_id), walk
    #    cumulative AE through the tier schedule, and assign the exact tier
    #    rate(s) to each row's AE segments. Boundary-crossing rows split.
    standard_gross = round(sum(r["gross_revenue"] for r in rows
                                if (r.get("pricing_type") or "").upper() != "FIXED_PACKAGE"), 2)
    fixed_gross = round(sum(r["gross_revenue"] for r in rows
                              if (r.get("pricing_type") or "").upper() == "FIXED_PACKAGE"), 2)
    rows, total_commission = _apply_progressive_commission_to_rows(rows, tiers)
    slabs = _slabs_for(total_ae, tiers)

    # Slab-level rev share / commission (aggregated from per-row segments) — used
    # for the summary table on the dashboard and the PDF.
    for s in slabs:
        s["revenue_share"] = 0.0
        s["commission"] = 0.0
    for r in rows:
        if r.get("tier_index") == 0:
            continue
        for seg in r.get("commission_segments") or []:
            idx = _tier_index_for_rate(seg["rate"], tiers) - 1
            if 0 <= idx < len(slabs):
                slabs[idx]["revenue_share"] = round(slabs[idx]["revenue_share"] + seg.get("revenue_share", 0), 2)
                slabs[idx]["commission"] = round(slabs[idx]["commission"] + seg.get("commission", 0), 2)

    total_gross = round(standard_gross + fixed_gross, 2)
    standard_net = round(standard_gross - total_commission, 2)
    net_cardr = round(standard_net + fixed_gross, 2)
    # Informational blended rate — display only. Never used as a per-row rate.
    blended_rate = (total_commission / standard_gross) if standard_gross > 0 else 0.0

    # -----------------------------------------------------------------------
    # Historical invoice reconstruction — SUM of customer-level subscription
    # prices (billed amounts). Commission is NOT deducted here (invoice = what
    # DealersLink is billed for). Commission analytics live in a separate
    # `commission_analytics` block below.
    # -----------------------------------------------------------------------
    # Package summary — grouped by (plan_name, package_size).
    pkg_summary = {}
    for r in rows:
        # Use plan_name for standard subs, "DL Custom-{customer}" for FIXED_PACKAGE rows
        # so each contractual fixed account surfaces as its own line in the Order Summary.
        if (r.get("pricing_type") or "").upper() == "FIXED_PACKAGE":
            pkg_size = r.get("package_size") or 0
            if pkg_size and pkg_size > 0:
                pkg_label = f"DL Custom-{pkg_size}"
            else:
                # Fallback: use the customer name so Lynch/Dutch/etc. surface distinctly.
                pkg_label = f"DL Custom · {r.get('customer_name')}"
        else:
            pkg_label = r.get("note") or f"{r.get('package_size', '?')} Scan Package"
        pkg_summary.setdefault(pkg_label, {
            "package": pkg_label, "quantity": 0, "amount": 0.0,
        })
        pkg_summary[pkg_label]["quantity"] += 1
        pkg_summary[pkg_label]["amount"] = round(
            pkg_summary[pkg_label]["amount"] + float(r.get("gross_revenue") or 0), 2)
    package_summary = sorted(pkg_summary.values(), key=lambda x: -x["amount"])

    # Historical invoice reconciliation (authoritative override — if set by an
    # admin via PUT /api/reseller/dealerlink/authoritative — is applied in the
    # route layer via _apply_authoritative, not here).
    invoice_total_computed = total_gross  # SUM of billing amounts, no commission.
    reconciliation = {
        "computed_invoice_total": invoice_total_computed,
        "package_summary_total": round(sum(p["amount"] for p in package_summary), 2),
        "customer_rollup_total": total_gross,
        "authoritative_total": None,
        "variance": None,
        "status": "OK",
        "note": ("Historical invoice = SUM of subscription_price for every DealerLink "
                  "customer active in the month. DealerLink commission is NOT deducted "
                  "from this figure; it is reported separately under Commission Analytics."),
    }
    # Reconciliation A + B: package total must equal customer rollup.
    if abs(reconciliation["package_summary_total"] - reconciliation["customer_rollup_total"]) > 0.01:
        reconciliation["status"] = "MISMATCH"

    # Legacy tier_used (for backwards compat with locked invoices).
    attained_tier = None
    if slabs:
        attained_tier = {
            "min_accounts": slabs[-1]["min_ae"],
            "max_accounts": slabs[-1]["max_ae"],
            "rate": slabs[-1]["rate"],
        }
    else:
        attained_tier = _pick_tier(total_ae, tiers)
    tier_rate = float(attained_tier["rate"]) if attained_tier else 0.0

    commission_structure_label = "Progressive · " + " / ".join(
        f"{int(s['rate'] * 100)}%" for s in slabs
    ) if slabs else f"{int(tier_rate * 100)}%"
    tier_label = (
        "Progressive · " + " · ".join(
            f"{s['ae']:g} AE @ {int(s['rate'] * 100)}%" for s in slabs
        )
    ) if slabs else "—"

    # Count customers by pricing bucket.
    standard_customers = sum(1 for r in rows if (r.get("pricing_type") or "").upper() != "FIXED_PACKAGE")
    fixed_customers = len(rows) - standard_customers

    summary = {
        "total_customers": len(rows),
        "standard_customers": standard_customers,
        "fixed_package_customers": fixed_customers,
        "account_equivalents": total_ae,
        "standard_account_equivalents": standard_ae,
        "fixed_package_account_equivalents": fixed_ae,
        # ---- HISTORICAL INVOICE (primary) — no commission deducted --------
        "invoice_total": invoice_total_computed,       # SUM of billing amounts
        "invoice_currency": "USD",
        "package_summary": package_summary,
        "reconciliation": reconciliation,
        # ---- COMMISSION ANALYTICS (secondary, informational) --------------
        "tier_rate": tier_rate,  # legacy — the top attained tier rate
        "blended_rate": round(blended_rate, 6),
        "tier_label": tier_label,
        "tier_min": attained_tier["min_accounts"] if attained_tier else None,
        "tier_max": attained_tier.get("max_accounts") if attained_tier else None,
        "commission_structure": commission_structure_label,
        "commission_slabs": slabs,
        "gross_revenue": total_gross,
        "standard_gross_revenue": standard_gross,
        "fixed_package_revenue": fixed_gross,
        "commission_dollars": total_commission,
        "standard_net_cardr_revenue": standard_net,
        "net_cardr_revenue": net_cardr,
        # `amount_due_cardr` retained for back-compat; equals net revenue
        # (invoice_total minus DealerLink commission — what CarDr keeps).
        "amount_due_cardr": net_cardr,
    }
    return {
        "month": month,
        # Rows preserve deterministic ordering (fixed first, then standard by
        # customer_id) so the frontend can group by tier_index and honor the
        # tier assignment used to compute commission.
        "rows": rows,
        "summary": summary,
        "tier_used": attained_tier,
        "tiers": tiers,
        "specials_used": [str(s.get("_id")) for s in active_specials],
    }


def _render_dealerlink_pdf(month, report):
    """Render a branded DealersLink Monthly Invoice PDF using ReportLab."""
    from io import BytesIO  # noqa: PLC0415
    from pathlib import Path  # noqa: PLC0415
    from reportlab.lib import colors  # noqa: PLC0415
    from reportlab.lib.pagesizes import LETTER, landscape  # noqa: PLC0415
    from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle  # noqa: PLC0415
    from reportlab.lib.units import inch  # noqa: PLC0415
    from reportlab.platypus import (  # noqa: PLC0415
        SimpleDocTemplate, Paragraph, Spacer, Table, TableStyle, Image,
    )

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf, pagesize=landscape(LETTER),
        leftMargin=0.4 * inch, rightMargin=0.4 * inch,
        topMargin=0.4 * inch, bottomMargin=0.4 * inch,
        title=f"DealersLink Monthly Invoice — {month}",
    )
    styles = getSampleStyleSheet()

    # Brand colors match the app's violet/cyan gradient palette.
    BRAND_PURPLE = colors.HexColor("#7c3aed")
    BRAND_MAGENTA = colors.HexColor("#c026d3")
    DARK_BG = colors.HexColor("#0d1322")
    LIGHT_TEXT = colors.HexColor("#e2e8f0")
    MUTED = colors.HexColor("#94a3b8")
    ROSE = colors.HexColor("#e11d48")
    LINE = colors.HexColor("#2c3850")

    body_style = ParagraphStyle("body", parent=styles["BodyText"], fontSize=8.5, leading=11)
    tiny_style = ParagraphStyle("tiny", parent=styles["BodyText"], fontSize=7.5, textColor=MUTED)
    section_style = ParagraphStyle(
        "sec", parent=styles["Heading3"], fontSize=10, textColor=BRAND_PURPLE,
        spaceBefore=6, spaceAfter=4, alignment=0,
    )

    y, mo = (int(x) for x in month.split("-")[:2])
    from datetime import date as _date  # noqa: PLC0415
    month_label = _date(y, mo, 1).strftime("%B %Y")
    generated_on = datetime.now(_srv().BIZ_TZ).strftime("%B %d, %Y · %I:%M %p ET")

    story = []

    # Header band with CarDr logo (top-left) + report title + right-aligned billing period.
    logo_path = Path(__file__).resolve().parent.parent / "static" / "cardr_logo.jpg"
    try:
        logo = Image(str(logo_path), width=1.8 * inch, height=0.9 * inch, kind="proportional")
    except Exception:
        logo = Paragraph('<font size="24" color="#ffffff"><b>CarDr</b></font>',
                         ParagraphStyle("lg", fontSize=24, textColor=colors.white))
    header_title = Paragraph(
        '<font size="10" color="#c4b5fd">DEALERSLINK</font><br/>'
        '<font size="18" color="#ffffff"><b>Monthly Invoice</b></font>',
        ParagraphStyle("ht", fontSize=18, leading=22, textColor=colors.white),
    )
    header_right = Paragraph(
        f'<para align="right"><font size="9" color="#e2e8f0">Billing Period</font><br/>'
        f'<font size="14" color="#ffffff"><b>{month_label}</b></font><br/>'
        f'<font size="8" color="#94a3b8">Generated {generated_on}</font></para>',
        ParagraphStyle("hr", fontSize=9),
    )
    hdr_tbl = Table([[logo, header_title, header_right]],
                    colWidths=[2.1 * inch, 4.1 * inch, 3.8 * inch])
    hdr_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.white),
        ("VALIGN", (0, 0), (0, 0), "MIDDLE"),
        ("VALIGN", (1, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (1, 0), (-1, -1), DARK_BG),
        ("LEFTPADDING", (0, 0), (-1, -1), 16),
        ("RIGHTPADDING", (0, 0), (-1, -1), 16),
        ("TOPPADDING", (0, 0), (-1, -1), 14),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 14),
        ("LINEBELOW", (0, 0), (-1, -1), 3, BRAND_MAGENTA),
    ]))
    story.append(hdr_tbl)
    story.append(Spacer(1, 0.15 * inch))

    # Bill To / Bill From block
    summary = report.get("summary") or {}
    from_txt = Paragraph(
        '<b>Bill From</b><br/>CarDr, Inc.<br/>Corporate Billing<br/>billing@cardr.com',
        body_style,
    )
    to_txt = Paragraph(
        '<b>Bill To</b><br/>DealersLink<br/>Attn: Accounts Payable<br/>Reseller Channel',
        body_style,
    )
    invoice_meta = Paragraph(
        f'<b>Invoice #</b>: DL-{month.replace("-", "")}<br/>'
        f'<b>Period:</b> {month_label}<br/>'
        f'<b>Status:</b> {"LOCKED" if report.get("locked") else "PREVIEW"}',
        body_style,
    )
    meta_tbl = Table([[from_txt, to_txt, invoice_meta]], colWidths=[3.4 * inch, 3.4 * inch, 3.2 * inch])
    meta_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("LEFTPADDING", (0, 0), (-1, -1), 10),
        ("TOPPADDING", (0, 0), (-1, -1), 8),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#141b2d")),
        ("TEXTCOLOR", (0, 0), (-1, -1), LIGHT_TEXT),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 0.15 * inch))

    # Summary cards
    def _usd(n): return "$" + f"{(n or 0):,.2f}"
    def _num(n): return f"{(n or 0):,.2f}"
    sum_rows = [
        [
            Paragraph(f'<font size="7" color="#94a3b8">ACTIVE CUSTOMERS</font><br/>'
                      f'<font size="15" color="#ffffff"><b>{summary.get("total_customers", 0)}</b></font><br/>'
                      f'<font size="7" color="#94a3b8">{summary.get("standard_customers", 0)} std · '
                      f'{summary.get("fixed_package_customers", 0)} fixed</font>', body_style),
            Paragraph(f'<font size="7" color="#94a3b8">TOTAL ACCOUNT EQUIVS</font><br/>'
                      f'<font size="15" color="#ffffff"><b>{_num(summary.get("account_equivalents"))}</b></font><br/>'
                      f'<font size="7" color="#94a3b8">Std {_num(summary.get("standard_account_equivalents"))} · '
                      f'Fixed {_num(summary.get("fixed_package_account_equivalents"))}</font>', body_style),
            Paragraph(f'<font size="7" color="#94a3b8">COMMISSION STRUCTURE</font><br/>'
                      f'<font size="14" color="#c4b5fd"><b>Progressive 20% / 25% / 30%</b></font><br/>'
                      f'<font size="7" color="#94a3b8">Effective blended {(summary.get("blended_rate") or 0) * 100:.2f}% · <i>informational only</i></font>', body_style),
            Paragraph(f'<font size="7" color="#94a3b8">TOTAL DUE CARDR</font><br/>'
                      f'<font size="15" color="#6ee7b7"><b>{_usd(summary.get("amount_due_cardr"))}</b></font><br/>'
                      f'<font size="7" color="#94a3b8">Net of commission</font>', body_style),
        ]
    ]
    sum_tbl = Table(sum_rows, colWidths=[2.5 * inch] * 4)
    sum_tbl.setStyle(TableStyle([
        ("VALIGN", (0, 0), (-1, -1), "TOP"),
        ("BACKGROUND", (0, 0), (-1, -1), DARK_BG),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
        ("LINEAFTER", (0, 0), (2, 0), 0.4, LINE),
    ]))
    story.append(sum_tbl)
    story.append(Spacer(1, 0.12 * inch))

    # DealerLink Commission Policy — prominent on page 1
    policy_body = Paragraph(
        '<b><font color="#c4b5fd">DEALERLINK COMMISSION POLICY</font></b><br/>'
        '<font color="#e2e8f0">Commission is calculated <b>progressively</b> on active 100-scan-equivalent accounts '
        '(similar to a graduated tax schedule):</font><br/>'
        '<font color="#e2e8f0">'
        '&nbsp;&nbsp;• First <b>20 AE</b> @ <b><font color="#67e8f9">20%</font></b> commission<br/>'
        '&nbsp;&nbsp;• AE <b>21–50</b> @ <b><font color="#fcd34d">25%</font></b> commission<br/>'
        '&nbsp;&nbsp;• AE <b>51+</b> @ <b><font color="#fda4af">30%</font></b> commission'
        '</font><br/>'
        '<font color="#94a3b8" size="8">Higher tiers apply only to the incremental AE within that tier. Earlier AE '
        'retain their original commission rate. FIXED_PACKAGE accounts count toward AE volume but receive no '
        'additional percentage commission.</font>',
        ParagraphStyle("policy", fontSize=9.5, leading=13, textColor=LIGHT_TEXT),
    )
    policy_tbl = Table([[policy_body]], colWidths=[10 * inch])
    policy_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#0b1226")),
        ("BOX", (0, 0), (-1, -1), 1.2, BRAND_PURPLE),
        ("LEFTPADDING", (0, 0), (-1, -1), 14),
        ("RIGHTPADDING", (0, 0), (-1, -1), 14),
        ("TOPPADDING", (0, 0), (-1, -1), 10),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 10),
    ]))
    story.append(policy_tbl)
    story.append(Spacer(1, 0.15 * inch))

    # Progressive slab breakdown table
    slabs = summary.get("commission_slabs") or []
    if slabs:
        story.append(Paragraph("PROGRESSIVE COMMISSION SLABS · applied to standard gross revenue", section_style))
        slab_hdr = ["AE Range", "Volume", "Rate", "Standard Rev Share", "Commission"]
        slab_data = [slab_hdr]
        for s in slabs:
            rng = f"{s['min_ae']}{'–' + str(s['max_ae']) if s.get('max_ae') else '+'}"
            slab_data.append([
                rng,
                f"{s['ae']:.2f} AE",
                f"{int(s['rate'] * 100)}%",
                _usd(s.get("revenue_share")),
                "− " + _usd(s.get("commission")),
            ])
        # Totals row
        slab_data.append([
            "Total", f"{summary.get('account_equivalents', 0):.2f} AE",
            f"Blended {(summary.get('blended_rate') or 0) * 100:.2f}%",
            _usd(summary.get("standard_gross_revenue")),
            "− " + _usd(summary.get("commission_dollars")),
        ])
        slab_tbl = Table(slab_data, colWidths=[1.5 * inch, 1.6 * inch, 1.5 * inch, 2.5 * inch, 2.9 * inch])
        slab_tbl.setStyle(TableStyle([
            ("FONTSIZE", (0, 0), (-1, -1), 9),
            ("BACKGROUND", (0, 0), (-1, 0), BRAND_PURPLE),
            ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
            ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
            ("BACKGROUND", (0, 1), (-1, -2), colors.HexColor("#141b2d")),
            ("TEXTCOLOR", (0, 1), (-1, -2), LIGHT_TEXT),
            ("BACKGROUND", (0, -1), (-1, -1), colors.HexColor("#1e1b4b")),
            ("TEXTCOLOR", (0, -1), (-1, -1), colors.white),
            ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
            ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ("ALIGN", (0, 0), (0, -1), "LEFT"),
            ("TEXTCOLOR", (-1, 1), (-1, -2), ROSE),
            ("BOX", (0, 0), (-1, -1), 0.5, LINE),
            ("INNERGRID", (0, 0), (-1, -1), 0.25, LINE),
            ("TOPPADDING", (0, 0), (-1, -1), 6),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
            ("LEFTPADDING", (0, 0), (-1, -1), 10),
            ("RIGHTPADDING", (0, 0), (-1, -1), 10),
        ]))
        story.append(slab_tbl)
        story.append(Spacer(1, 0.15 * inch))

    # Revenue Recap block
    story.append(Paragraph("REVENUE RECAP", section_style))
    recap = [
        ["Standard Gross Revenue", _usd(summary.get("standard_gross_revenue"))],
        [f"DealersLink Commission ({summary.get('commission_structure') or ''} · on standard revenue only)",
         "− " + _usd(summary.get("commission_dollars"))],
        ["Standard Net CarDr Revenue", _usd(summary.get("standard_net_cardr_revenue"))],
        ["FIXED_PACKAGE Revenue (100% to CarDr, no commission)", _usd(summary.get("fixed_package_revenue"))],
        ["Total Amount Due to CarDr", _usd(summary.get("amount_due_cardr"))],
    ]
    recap_tbl = Table(recap, colWidths=[6.5 * inch, 3.5 * inch])
    recap_tbl.setStyle(TableStyle([
        ("FONTSIZE", (0, 0), (-1, -1), 9.5),
        ("TEXTCOLOR", (0, 0), (-1, -1), LIGHT_TEXT),
        ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#141b2d")),
        ("LEFTPADDING", (0, 0), (-1, -1), 12),
        ("RIGHTPADDING", (0, 0), (-1, -1), 12),
        ("TOPPADDING", (0, 0), (-1, -1), 6),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 6),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
        ("LINEBELOW", (0, 0), (-1, -2), 0.25, LINE),
        ("ALIGN", (1, 0), (1, -1), "RIGHT"),
        ("TEXTCOLOR", (1, 1), (1, 1), ROSE),
        ("TEXTCOLOR", (1, 2), (1, 2), colors.HexColor("#6ee7b7")),
        ("TEXTCOLOR", (0, -1), (-1, -1), colors.white),
        ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
        ("BACKGROUND", (0, -1), (-1, -1), BRAND_PURPLE),
        ("FONTSIZE", (0, -1), (-1, -1), 11),
        ("TOPPADDING", (0, -1), (-1, -1), 8),
        ("BOTTOMPADDING", (0, -1), (-1, -1), 8),
    ]))
    story.append(recap_tbl)
    story.append(Spacer(1, 0.2 * inch))

    # Customer detail — grouped by tier with clear section headers.
    story.append(Paragraph("CUSTOMER DETAIL · GROUPED BY PROGRESSIVE TIER", section_style))
    hdr = ["Customer", "Pricing Type", "Pkg", "Actual", "Sub", "AE", "Gross", "Comm %", "Comm $", "Net", "Due"]
    data = [hdr]
    row_kinds = ["header"]  # per-visible-row kind: header|group|fixed|std|split
    # Group rows by tier_index (0=FIXED, 1/2/3=std tiers).
    from collections import defaultdict as _dd  # noqa: PLC0415
    groups = _dd(list)
    for r in report.get("rows", []):
        groups[r.get("tier_index", 1)].append(r)
    group_order = sorted(groups.keys())
    for g_idx in group_order:
        if g_idx == 0:
            label = "FIXED PACKAGE ACCOUNTS · counts toward AE volume · $0 commission"
        else:
            slab = (summary.get("commission_slabs") or [])[g_idx - 1] if g_idx - 1 < len(summary.get("commission_slabs") or []) else None
            if slab:
                rng = f"AE {slab['min_ae']}–{slab['max_ae']}" if slab.get("max_ae") else f"AE {slab['min_ae']}+"
                label = f"TIER {g_idx} · {rng} · {int(slab['rate'] * 100)}% commission · {slab['ae']:g} AE · commission {_usd(slab['commission'])}"
            else:
                label = f"TIER {g_idx}"
        data.append([label, "", "", "", "", "", "", "", "", "", ""])
        row_kinds.append("group")
        for r in groups[g_idx]:
            comm_label = r.get("commission_label") or f"{((r.get('commission_rate') or 0) * 100):.1f}%"
            data.append([
                (r.get("customer_name") or "")[:32],
                (r.get("pricing_type") or "").replace("_", " ").title(),
                f"{r.get('package_size') or '—'}",
                f"{r.get('actual_scans') or 0:,}",
                f"{r.get('active_sub_scans') or 0:,}",
                f"{(r.get('account_equivalent') or 0):.2f}" + ("*" if r.get("is_split") else ""),
                _usd(r.get("gross_revenue")),
                comm_label,
                _usd(r.get("commission_dollars")),
                _usd(r.get("net_cardr_revenue")),
                _usd(r.get("amount_due_cardr")),
            ])
            if g_idx == 0:
                row_kinds.append("fixed")
            elif r.get("is_split"):
                row_kinds.append("split")
            else:
                row_kinds.append("std")

    detail_tbl = Table(data, colWidths=[
        1.7 * inch, 1.0 * inch, 0.55 * inch, 0.55 * inch, 0.55 * inch, 0.45 * inch,
        0.85 * inch, 0.85 * inch, 0.85 * inch, 0.9 * inch, 0.9 * inch,
    ], repeatRows=1)
    detail_style = [
        ("FONTSIZE", (0, 0), (-1, -1), 7.5),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("BACKGROUND", (0, 0), (-1, 0), BRAND_PURPLE),
        ("TEXTCOLOR", (0, 0), (-1, 0), colors.white),
        ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
        ("BOX", (0, 0), (-1, -1), 0.5, LINE),
        ("INNERGRID", (0, 0), (-1, -1), 0.2, colors.HexColor("#e5e7eb")),
        ("ALIGN", (2, 1), (-1, -1), "RIGHT"),
        ("TOPPADDING", (0, 0), (-1, -1), 4),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4),
        ("LEFTPADDING", (0, 0), (-1, -1), 4),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4),
    ]
    for i, kind in enumerate(row_kinds):
        if kind == "group":
            detail_style.append(("SPAN", (0, i), (-1, i)))
            detail_style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#1e1b4b")))
            detail_style.append(("TEXTCOLOR", (0, i), (-1, i), colors.white))
            detail_style.append(("FONTNAME", (0, i), (-1, i), "Helvetica-Bold"),)
            detail_style.append(("ALIGN", (0, i), (-1, i), "LEFT"))
            detail_style.append(("FONTSIZE", (0, i), (-1, i), 8.5))
        elif kind == "fixed":
            detail_style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#f5f3ff")))
            detail_style.append(("TEXTCOLOR", (7, i), (7, i), colors.HexColor("#6d28d9")))  # Comm % col
            detail_style.append(("FONTNAME", (7, i), (7, i), "Helvetica-Bold"))
        elif kind == "split":
            detail_style.append(("BACKGROUND", (0, i), (-1, i), colors.HexColor("#fff7ed")))
            detail_style.append(("TEXTCOLOR", (7, i), (7, i), colors.HexColor("#c2410c")))
            detail_style.append(("FONTNAME", (7, i), (7, i), "Helvetica-Bold"))
    detail_tbl.setStyle(TableStyle(detail_style))
    story.append(detail_tbl)
    story.append(Spacer(1, 0.15 * inch))

    story.append(Paragraph(
        '<font color="#94a3b8">Rate labels above show the exact contractual commission tier for each row '
        '(20% / 25% / 30% / FIXED). Boundary-crossing rows show a Split label indicating the AE was allocated '
        'across two tiers. The "Effective Blended Commission" figure in the summary is informational only — '
        'it is never applied as a per-customer commission rate. Standard AE derives from the subscription '
        'package purchased ($499=1.00 AE, $249=0.50 AE, $109=0.25 AE), not from actual scans performed.</font>',
        tiny_style,
    ))

    doc.build(story)
    return buf.getvalue()


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------
class TierRow(BaseModel):
    min_accounts: int = Field(ge=0)
    max_accounts: Optional[int] = None
    rate: float = Field(ge=0, le=1)


class TiersInput(BaseModel):
    tiers: list[TierRow]


class PlanScanRow(BaseModel):
    plan_id: int
    plan_name: Optional[str] = ""
    included_scans: int = Field(ge=0)


class PlanScanInput(BaseModel):
    plans: list[PlanScanRow]


class SpecialAccountInput(BaseModel):
    customer_id: Optional[int] = None
    customer_name: str
    reseller_id: str = DEALERLINK_RESELLER_ID
    pricing_type: str  # SPECIAL_PER_SCAN | FIXED_PACKAGE | PER_SCAN_UNCAPPED
    included_scans: int = Field(default=0, ge=0)
    price_per_scan: float = Field(default=0, ge=0)
    fixed_package_price: float = Field(default=0, ge=0)
    # Override for the 100-scan-account-equivalent. When set, use this directly instead
    # of deriving from `included_scans / 100` — e.g. a named account with contractual
    # account count that doesn't map cleanly to scans.
    fixed_account_count: Optional[float] = Field(default=None, ge=0)
    commission_override: Optional[float] = Field(default=None, ge=0, le=1)
    effective_date: Optional[str] = None
    expiration_date: Optional[str] = None
    active: bool = True
    notes: Optional[str] = ""


class LockInput(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")


class AuthoritativeInput(BaseModel):
    """Manual/authoritative historical invoice amount for reconciliation.
    Set `authoritative_total = None` to clear the override."""
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    authoritative_total: Optional[float] = None
    invoice_number: Optional[str] = ""
    note: Optional[str] = ""


def _apply_authoritative(report, auth_doc):
    """Merge an authoritative-invoice override into the report's summary +
    reconciliation. Called after `_build_dealerlink_report` returns."""
    summary = report.get("summary") or {}
    recon = dict(summary.get("reconciliation") or {})
    auth_total = float(auth_doc.get("authoritative_total") or 0) or None
    if auth_total is not None:
        computed = float(recon.get("computed_invoice_total") or 0)
        variance = round(computed - auth_total, 2)
        recon["authoritative_total"] = auth_total
        recon["variance"] = variance
        recon["status"] = "OK" if abs(variance) < 0.01 else "VARIANCE"
        recon["authoritative_invoice_number"] = auth_doc.get("invoice_number")
        recon["authoritative_note"] = auth_doc.get("note")
        summary["reconciliation"] = recon
        # When an authoritative override is set, expose it as the primary
        # invoice_total (the historical source-of-truth). Keep the computed
        # figure available under `computed_invoice_total`.
        summary["computed_invoice_total"] = summary.get("invoice_total")
        summary["invoice_total"] = auth_total
        summary["invoice_number"] = auth_doc.get("invoice_number")
        report["summary"] = summary


def _special_out(d):
    return {
        "id": str(d["_id"]),
        "customer_id": d.get("customer_id"),
        "customer_name": d.get("customer_name") or "",
        "reseller_id": d.get("reseller_id") or DEALERLINK_RESELLER_ID,
        "pricing_type": d.get("pricing_type") or "",
        "included_scans": int(d.get("included_scans") or 0),
        "price_per_scan": float(d.get("price_per_scan") or 0),
        "fixed_package_price": float(d.get("fixed_package_price") or 0),
        "fixed_account_count": d.get("fixed_account_count"),
        "commission_override": d.get("commission_override"),
        "effective_date": d.get("effective_date"),
        "expiration_date": d.get("expiration_date"),
        "active": bool(d.get("active", True)),
        "notes": d.get("notes") or "",
        "created_at": d.get("created_at"),
        "updated_at": d.get("updated_at"),
    }


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
# The APIRouter is (re)constructed inside `_bind_routes()` so the real
# `get_current_user` dependency from server.py can be resolved at bind time
# (avoids "module `server` not fully loaded yet" during import of this file).
router = APIRouter()


def _bind_routes():
    """Attach endpoints with the real `get_current_user` dependency resolved at
    module-init time. This runs once, from `init(...)`, after server.py has
    finished defining its shared infrastructure."""
    global router
    router = APIRouter()
    srv = _srv()
    auth = Depends(srv.get_current_user)
    run_in_threadpool = srv.run_in_threadpool

    @router.get("/reseller/commissions")
    async def get_reseller_commissions(reseller_id: str = Query(DEALERLINK_RESELLER_ID), _=auth):
        tiers = await _dealerlink_tiers() if reseller_id == DEALERLINK_RESELLER_ID else []
        return {"reseller_id": reseller_id, "tiers": tiers}

    @router.put("/reseller/commissions")
    async def update_reseller_commissions(body: TiersInput,
                                          reseller_id: str = Query(DEALERLINK_RESELLER_ID), _=auth):
        tiers = [t.model_dump() for t in body.tiers]
        await srv.db.reseller_commissions.update_one(
            {"_id": reseller_id},
            {"$set": {"tiers": tiers, "updated_at": datetime.now(timezone.utc).isoformat()}},
            upsert=True,
        )
        return {"reseller_id": reseller_id, "tiers": tiers}

    @router.get("/reseller/plan-scans")
    async def get_plan_scans(_=auth):
        doc = await srv.db.plan_scan_map.find_one({"_id": "plan_scan_map"}) or {}
        return {"plans": doc.get("plans", [])}

    @router.put("/reseller/plan-scans")
    async def update_plan_scans(body: PlanScanInput, _=auth):
        plans = [p.model_dump() for p in body.plans]
        await srv.db.plan_scan_map.update_one(
            {"_id": "plan_scan_map"},
            {"$set": {"plans": plans, "updated_at": datetime.now(timezone.utc).isoformat()}},
            upsert=True,
        )
        return {"plans": plans}

    @router.get("/reseller/special-accounts")
    async def list_special_accounts(reseller_id: str = Query(None), _=auth):
        q = {"reseller_id": reseller_id} if reseller_id else {}
        docs = [d async for d in srv.db.special_account_pricing.find(q).sort("customer_name", 1).limit(10000)]
        return {"items": [_special_out(d) for d in docs]}

    @router.post("/reseller/special-accounts")
    async def create_special_account(body: SpecialAccountInput, _=auth):
        if body.pricing_type not in ("SPECIAL_PER_SCAN", "FIXED_PACKAGE", "PER_SCAN_UNCAPPED"):
            raise HTTPException(status_code=400, detail="Invalid pricing_type")
        now = datetime.now(timezone.utc).isoformat()
        doc = body.model_dump()
        doc["created_at"] = now
        doc["updated_at"] = now
        res = await srv.db.special_account_pricing.insert_one(doc)
        doc["_id"] = res.inserted_id
        return _special_out(doc)

    @router.put("/reseller/special-accounts/{special_id}")
    async def update_special_account(special_id: str, body: SpecialAccountInput, _=auth):
        try:
            oid = ObjectId(special_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid id")
        if body.pricing_type not in ("SPECIAL_PER_SCAN", "FIXED_PACKAGE", "PER_SCAN_UNCAPPED"):
            raise HTTPException(status_code=400, detail="Invalid pricing_type")
        upd = body.model_dump()
        upd["updated_at"] = datetime.now(timezone.utc).isoformat()
        r = await srv.db.special_account_pricing.update_one({"_id": oid}, {"$set": upd})
        if r.matched_count == 0:
            raise HTTPException(status_code=404, detail="Special account not found")
        doc = await srv.db.special_account_pricing.find_one({"_id": oid})
        return _special_out(doc)

    @router.delete("/reseller/special-accounts/{special_id}")
    async def delete_special_account(special_id: str, _=auth):
        try:
            oid = ObjectId(special_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid id")
        r = await srv.db.special_account_pricing.delete_one({"_id": oid})
        if r.deleted_count == 0:
            raise HTTPException(status_code=404, detail="Special account not found")
        return {"ok": True}

    @router.get("/reseller/dealerlink/monthly")
    async def dealerlink_monthly(month: str = Query(None), _=auth):
        if not month:
            et_now = datetime.now(srv.BIZ_TZ)
            month = f"{et_now.year}-{et_now.month:02d}"
        tiers = await _dealerlink_tiers()
        plan_map = await _plan_scan_map()
        specials = await _fetch_dealerlink_specials(active_only=True)
        auth_doc = await srv.db.dealerlink_authoritative.find_one({"month": month})
        locked = await srv.db.dealerlink_invoices.find_one({"month": month})
        if locked:
            report = {
                "month": month,
                "rows": locked.get("rows", []),
                "summary": locked.get("summary", {}),
                "tier_used": locked.get("tier_used"),
                "tiers": locked.get("tiers_snapshot") or tiers,
                "locked": True,
                "locked_at": locked.get("locked_at"),
                "locked_by": locked.get("locked_by"),
            }
        else:
            report = await run_in_threadpool(_build_dealerlink_report, month, tiers, plan_map, specials)
            report["locked"] = False
        # Merge authoritative-amount override + reconciliation.
        if auth_doc:
            _apply_authoritative(report, auth_doc)
        first = date(int(month.split("-")[0]), int(month.split("-")[1]), 1)
        report["month_label"] = first.strftime("%B %Y")
        return report

    @router.get("/reseller/dealerlink/authoritative")
    async def get_authoritative(month: str = Query(...), _=auth):
        if not re.match(r"^\d{4}-\d{2}$", month):
            raise HTTPException(status_code=400, detail="Invalid month")
        doc = await srv.db.dealerlink_authoritative.find_one({"month": month})
        if not doc:
            return {"month": month, "authoritative_total": None, "invoice_number": None, "note": None}
        return {
            "month": month,
            "authoritative_total": doc.get("authoritative_total"),
            "invoice_number": doc.get("invoice_number"),
            "note": doc.get("note"),
            "updated_at": doc.get("updated_at"),
            "updated_by": doc.get("updated_by"),
        }

    @router.put("/reseller/dealerlink/authoritative")
    async def set_authoritative(body: AuthoritativeInput, request: Request, _=auth):
        actor = getattr(request.state, "user", None) or {}
        if body.authoritative_total is None:
            await srv.db.dealerlink_authoritative.delete_one({"month": body.month})
            return {"ok": True, "cleared": True}
        upd = {
            "authoritative_total": float(body.authoritative_total),
            "invoice_number": body.invoice_number or "",
            "note": body.note or "",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "updated_by": actor.get("email") or "system",
        }
        await srv.db.dealerlink_authoritative.update_one(
            {"month": body.month}, {"$set": upd}, upsert=True,
        )
        return {"ok": True, **upd, "month": body.month}

    @router.post("/reseller/dealerlink/lock")
    async def dealerlink_lock(body: LockInput, current=auth):
        tiers = await _dealerlink_tiers()
        plan_map = await _plan_scan_map()
        specials = await _fetch_dealerlink_specials(active_only=True)
        existing = await srv.db.dealerlink_invoices.find_one({"month": body.month})
        if existing:
            raise HTTPException(status_code=409, detail=f"Invoice already locked for {body.month}")
        report = await run_in_threadpool(_build_dealerlink_report, body.month, tiers, plan_map, specials)
        snap = {
            "month": body.month,
            "rows": report["rows"],
            "summary": report["summary"],
            "tier_used": report["tier_used"],
            "tiers_snapshot": report["tiers"],
            "specials_used": report["specials_used"],
            "locked_at": datetime.now(timezone.utc).isoformat(),
            "locked_by": (current or {}).get("email"),
        }
        await srv.db.dealerlink_invoices.insert_one(snap)
        return {"ok": True, "month": body.month, "summary": snap["summary"]}

    @router.delete("/reseller/dealerlink/lock/{month}")
    async def dealerlink_unlock(month: str, _=auth):
        if not re.match(r"^\d{4}-\d{2}$", month):
            raise HTTPException(status_code=400, detail="Invalid month")
        r = await srv.db.dealerlink_invoices.delete_one({"month": month})
        if r.deleted_count == 0:
            raise HTTPException(status_code=404, detail="No locked invoice for that month")
        return {"ok": True}

    @router.get("/reseller/dealerlink/pdf")
    async def dealerlink_pdf(month: str = Query(...), _=auth):
        """Generate a branded PDF invoice for the DealersLink Monthly Report."""
        if not re.match(r"^\d{4}-\d{2}$", month):
            raise HTTPException(status_code=400, detail="Invalid month")
        tiers = await _dealerlink_tiers()
        plan_map = await _plan_scan_map()
        specials = await _fetch_dealerlink_specials(active_only=True)
        locked = await srv.db.dealerlink_invoices.find_one({"month": month})
        if locked:
            report = {
                "month": month,
                "rows": locked.get("rows", []),
                "summary": locked.get("summary", {}),
                "tier_used": locked.get("tier_used"),
                "locked": True,
                "locked_at": locked.get("locked_at"),
            }
        else:
            report = await run_in_threadpool(_build_dealerlink_report, month, tiers, plan_map, specials)
            report["locked"] = False
        pdf_bytes = await run_in_threadpool(_render_dealerlink_pdf, month, report)
        from starlette.responses import StreamingResponse  # noqa: PLC0415
        import io  # noqa: PLC0415
        fname = f"dealerslink_monthly_invoice_{month}.pdf"
        return StreamingResponse(
            io.BytesIO(pdf_bytes),
            media_type="application/pdf",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )


# ---------------------------------------------------------------------------
# Startup seed
# ---------------------------------------------------------------------------
async def seed_dealerlink_defaults():
    """Seed default DealersLink commission tiers + named special accounts
    (idempotent — only inserts if not already present). Also patches Oxmoor's
    existing row with `fixed_account_count` if it was seeded before that field
    was introduced. Called from server.py on startup."""
    srv = _srv()
    db = srv.db

    # 1) Default reseller commission tiers.
    doc = await db.reseller_commissions.find_one({"_id": DEALERLINK_RESELLER_ID})
    if not doc:
        await db.reseller_commissions.insert_one({
            "_id": DEALERLINK_RESELLER_ID,
            "tiers": DEFAULT_DEALERLINK_TIERS,
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })
        logger.info("Seeded default DealersLink commission tiers")

    # 2) Named DealersLink special accounts (idempotent).
    # Each entry: (name_regex, MySQL search LIKE terms, template).
    named_seeds = [
        {
            "match_regex": "^OXMOOR",
            "mysql_like": ["%oxmoor%"],
            "template": {
                "customer_name": "OXMOOR Auto Group",
                "pricing_type": "FIXED_PACKAGE",
                "included_scans": 1100,
                "price_per_scan": 0,
                "fixed_package_price": 2200.00,
                "fixed_account_count": 4.00,
                "commission_override": None,
                "notes": "Named account · $2,200 flat NET revenue/mo (expected volume ~1,100 scans) · fixed account count 4.00.",
            },
        },
        {
            "match_regex": "^Dutch Miller",
            "mysql_like": ["%dutch miller%"],
            "template": {
                "customer_name": "Dutch Miller Kia CDJR of Charleston",
                "pricing_type": "FIXED_PACKAGE",
                "included_scans": 0,
                "price_per_scan": 0,
                "fixed_package_price": 825.00,
                "fixed_account_count": 3.00,
                "commission_override": None,
                "notes": "Named account · $825 flat · fixed account count 3.00.",
            },
        },
        {
            "match_regex": "^Lynch",
            "mysql_like": ["%lynch auto%", "%lynch %"],
            "template": {
                "customer_name": "Lynch Auto Group",
                "pricing_type": "FIXED_PACKAGE",
                "included_scans": 0,
                "price_per_scan": 0,
                "fixed_package_price": 900.00,
                "fixed_account_count": 4.00,
                "commission_override": None,
                "notes": "Named account · $900 flat · fixed account count 4.00.",
            },
        },
    ]

    for seed in named_seeds:
        existing = await db.special_account_pricing.find_one({
            "reseller_id": DEALERLINK_RESELLER_ID,
            "customer_name": {"$regex": seed["match_regex"], "$options": "i"},
        })
        if existing:
            # Backfill fixed_account_count on rows seeded before the field existed.
            if existing.get("fixed_account_count") is None:
                await db.special_account_pricing.update_one(
                    {"_id": existing["_id"]},
                    {"$set": {"fixed_account_count": seed["template"]["fixed_account_count"],
                              "updated_at": datetime.now(timezone.utc).isoformat()}},
                )
                logger.info("Backfilled fixed_account_count=%s for %s",
                            seed["template"]["fixed_account_count"],
                            existing.get("customer_name"))
            continue
        # Try MySQL lookup for the real location.id.
        cust_id = None
        for like in seed["mysql_like"]:
            try:
                row = await srv.run_in_threadpool(
                    srv.fetch_one,
                    """SELECT id FROM locations
                       WHERE (LOWER(COALESCE(dba_name,''))  LIKE %s
                           OR LOWER(COALESCE(legal_name,'')) LIKE %s)
                       ORDER BY id LIMIT 1""",
                    [like, like],
                )
                if row:
                    cust_id = int(row["id"])
                    break
            except Exception as ex:
                logger.warning("MySQL lookup for %s failed: %s", seed["match_regex"], ex)
                break
        now = datetime.now(timezone.utc).isoformat()
        record = {
            "customer_id": cust_id,
            "reseller_id": DEALERLINK_RESELLER_ID,
            "effective_date": None,
            "expiration_date": None,
            "active": True,
            "created_at": now,
            "updated_at": now,
            **seed["template"],
        }
        await db.special_account_pricing.insert_one(record)
        logger.info("Seeded DealersLink named account %s (customer_id=%s, fixed_account_count=%s)",
                    seed["template"]["customer_name"], cust_id,
                    seed["template"]["fixed_account_count"])


def init(app_router):
    """Attach the reseller routes onto the parent API router. Called from
    server.py *after* the shared infrastructure is defined."""
    _bind_routes()
    app_router.include_router(router)
