"""Monthly collections tracking for the finance team.

For every partner, for every billing month, we track:
  - live `amount_due` (computed on-the-fly from the existing revenue engine so we
    never duplicate revenue calculations)
  - `payments`: array of partial-payment records (immutable audit log)
  - `adjustments`: array of manual adjustment records (immutable audit log)
  - derived `amount_received`, `pending`, and `status` (Pending/Partial/Received)

DealersLink is an INDIRECT / reseller channel — its amount_due uses the NET CarDr
revenue (post-commission) from the DealersLink Monthly Billing Report, matching what
CarDr actually invoices DealersLink.

Storage lives in `db.collections` — one document per (partner_id, month). Documents
are lazily created on first payment/adjustment. If no doc exists, the row is
displayed with `amount_received=0` and status `Pending`.
"""
from __future__ import annotations
import calendar
import logging
import re
from datetime import date, datetime, timedelta, timezone
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query, Request
from pydantic import BaseModel, Field


logger = logging.getLogger(__name__)


def _srv():
    """Lazy import of the `server` module to avoid circular imports."""
    import server  # noqa: PLC0415
    return server


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _status(amount_due, amount_received):
    if amount_received <= 0:
        return "Pending"
    if amount_received < amount_due:
        return "Partial"
    return "Received"


def _last_day_of_month(month):
    y, mo = (int(x) for x in month.split("-")[:2])
    return date(y, mo, calendar.monthrange(y, mo)[1])


async def _due_days_setting():
    """Global default number of days after month-end an invoice is due (e.g. Net 15)."""
    srv = _srv()
    doc = await srv.db.collections_settings.find_one({"_id": "global"})
    if doc and doc.get("due_days") is not None:
        try:
            return int(doc.get("due_days"))
        except (TypeError, ValueError):
            pass
    return 15


def _compute_due(month, doc_due_date, global_due_days, today):
    """Return (due_date, days_overdue). doc_due_date (per-row override) takes precedence."""
    if doc_due_date:
        try:
            dd = datetime.strptime(doc_due_date, "%Y-%m-%d").date()
        except ValueError:
            dd = _last_day_of_month(month) + timedelta(days=global_due_days)
    else:
        dd = _last_day_of_month(month) + timedelta(days=global_due_days)
    delta = (today - dd).days
    return dd.isoformat(), max(0, delta)


def _overdue_bucket(days):
    if days >= 90:
        return "90+"
    if days >= 60:
        return "60-89"
    if days >= 30:
        return "30-59"
    return "current"


def _payment_amount(p):
    """Payments recorded pre-adjustments store {amount}. Adjustments have signed amounts."""
    return float(p.get("amount") or 0)


def _totals(doc):
    """Return (amount_received, latest_payment_date, adjustments_sum, payments_list) for a doc."""
    payments = (doc or {}).get("payments") or []
    adjustments = (doc or {}).get("adjustments") or []
    received = round(sum(_payment_amount(p) for p in payments), 2)
    adj = round(sum(float(a.get("amount") or 0) for a in adjustments), 2)
    latest = None
    for p in payments:
        d = p.get("payment_date")
        if d and (latest is None or d > latest):
            latest = d
    return received, latest, adj, payments, adjustments


async def _partner_amount_due(month, partner_id):
    """Live amount due for a partner in the given month. DealersLink uses NET
    (post-commission). Other partners sum their direct revenue items."""
    srv = _srv()
    if int(partner_id) == srv.DEALERSLINK_PARTNER_ID:
        # DealersLink — use NET CarDr revenue from the reseller module.
        from routers.reseller import (  # noqa: PLC0415
            _dealerlink_tiers, _plan_scan_map, _fetch_dealerlink_specials,
            _build_dealerlink_report,
        )
        tiers = await _dealerlink_tiers()
        plans = await _plan_scan_map()
        specials = await _fetch_dealerlink_specials(active_only=True)
        report = await srv.run_in_threadpool(_build_dealerlink_report, month, tiers, plans, specials)
        return round(report["summary"]["net_cardr_revenue"], 2)
    # Non-DealersLink — sum direct revenue items filtered to this partner.
    _first, items = await srv.run_in_threadpool(
        srv._build_revenue_items, month, int(partner_id), None,
    )
    subtotal = sum(i["revenue"] for i in items)
    # Add code-clear revenue for that partner in that month.
    _f, _l, s_start, s_end = srv._month_bounds(month)
    _cc_count, cc_rev = await srv.run_in_threadpool(
        srv._code_clear_stats, s_start, s_end, int(partner_id), None,
    )
    # Add adapter revenue attributed to this partner (via location.partner_id).
    adapter_docs = [d async for d in srv.db.adapter_inventory.find({"month": month}).limit(5000)]
    adapter_items = srv._adapter_items_from_docs(adapter_docs, int(partner_id), None)
    hw_rev = sum(i["revenue"] for i in adapter_items)
    return round(subtotal + cc_rev + hw_rev, 2)


async def _partner_amounts_for_month(month):
    """Return dict{partner_id: {'name', 'amount_due', 'location_count'}} for the month.

    Uses the existing revenue engine so we don't duplicate calculations. DealersLink
    is overridden to use its NET revenue (post-commission)."""
    srv = _srv()
    _first, items = await srv.run_in_threadpool(srv._build_revenue_items, month, None, None)

    # Adapter (hardware) revenue attribution — group by partner.
    adapter_docs = [d async for d in srv.db.adapter_inventory.find({"month": month}).limit(5000)]
    adapter_items = srv._adapter_items_from_docs(adapter_docs, None, None)

    # Code-clear revenue is Manheim-only in current billing rules.
    _f, _l, s_start, s_end = srv._month_bounds(month)
    _cc_count, cc_rev = await srv.run_in_threadpool(srv._code_clear_stats, s_start, s_end, None, None)

    partners = {}
    def _add(pid, name, rev):
        if not pid:
            return
        row = partners.setdefault(int(pid), {"name": name or f"Partner #{pid}",
                                              "amount_due": 0.0, "locations": set()})
        row["amount_due"] += rev

    for i in items:
        pid = i.get("partner_id")
        _add(pid, i.get("partner"), i.get("revenue") or 0)
        if pid:
            partners[int(pid)]["locations"].add(i.get("location_id"))
    for i in adapter_items:
        _add(i.get("partner_id"), i.get("partner"), i.get("revenue") or 0)

    # Add code-clear revenue to Manheim (partner name 'Manheim Auctions-COX').
    for pid, row in partners.items():
        if "manheim" in (row["name"] or "").lower():
            row["amount_due"] += cc_rev
            break

    # DealersLink: replace gross with NET.
    if srv.DEALERSLINK_PARTNER_ID in partners:
        from routers.reseller import (  # noqa: PLC0415
            _dealerlink_tiers, _plan_scan_map, _fetch_dealerlink_specials,
            _build_dealerlink_report,
        )
        tiers = await _dealerlink_tiers()
        plans = await _plan_scan_map()
        specials = await _fetch_dealerlink_specials(active_only=True)
        report = await srv.run_in_threadpool(_build_dealerlink_report, month, tiers, plans, specials)
        partners[srv.DEALERSLINK_PARTNER_ID]["amount_due"] = round(
            report["summary"]["net_cardr_revenue"], 2
        )

    # Finalize
    out = {}
    for pid, row in partners.items():
        out[pid] = {
            "partner_name": row["name"],
            "amount_due": round(row["amount_due"], 2),
            "location_count": len(row["locations"]),
        }
    return out


async def _row_for_partner(month, partner_id, partner_info, doc, due_days=15, today=None):
    """Build a serializable collection-row for a single (partner, month)."""
    if today is None:
        today = datetime.now(_srv().BIZ_TZ).date()
    amount_due = float(partner_info["amount_due"])
    received, latest, adj, payments, adjustments = _totals(doc)
    # Adjustments modify the effective amount due (signed: negative = discount).
    effective_due = round(amount_due + adj, 2)
    pending = round(effective_due - received, 2)
    status = _status(effective_due, received)
    doc_due = (doc or {}).get("due_date")
    due_date, days_overdue = _compute_due(month, doc_due, due_days, today)
    # Only overdue if still owed money.
    if status == "Received" or pending <= 0:
        days_overdue = 0
    return {
        "partner_id": int(partner_id),
        "partner_name": partner_info["partner_name"],
        "location_count": partner_info["location_count"],
        "month": month,
        "amount_due": amount_due,
        "adjustments_total": adj,
        "effective_amount_due": effective_due,
        "amount_received": received,
        "pending": pending,
        "status": status,
        "latest_payment_date": latest,
        "payments_count": len(payments),
        "payments": payments,
        "adjustments": adjustments,
        "due_date": due_date,
        "days_overdue": days_overdue,
        "overdue_bucket": _overdue_bucket(days_overdue) if pending > 0 else "current",
        "updated_at": (doc or {}).get("updated_at"),
    }


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------
class PaymentInput(BaseModel):
    partner_id: int
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    amount: float = Field(gt=0)
    payment_date: str  # YYYY-MM-DD
    reference: Optional[str] = ""
    notes: Optional[str] = ""


class AdjustmentInput(BaseModel):
    partner_id: int
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    amount: float  # signed — negative reduces amount due
    reason: str


class SettingsInput(BaseModel):
    due_days: int = Field(ge=0, le=365)


class DueDateInput(BaseModel):
    partner_id: int
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    due_date: Optional[str] = None  # YYYY-MM-DD or None to clear override


class BulkReceiveInput(BaseModel):
    through_month: str = Field(pattern=r"^\d{4}-\d{2}$")
    dry_run: bool = True


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
router = APIRouter()


def _bind_routes():
    global router
    router = APIRouter()
    srv = _srv()
    auth = Depends(srv.get_current_user)

    @router.get("/collections/overdue")
    async def overdue_summary(months: int = Query(12, ge=1, le=36), _=auth):
        """Aggregate all partners with unpaid balances across recent months. Buckets
        are 30–59, 60–89, and 90+ days past the configured due date. Only positive
        `pending` balances count."""
        due_days = await _due_days_setting()
        et_now = datetime.now(srv.BIZ_TZ)
        today = et_now.date()
        buckets = {"30-59": {"count": 0, "amount": 0.0, "lines": []},
                   "60-89": {"count": 0, "amount": 0.0, "lines": []},
                   "90+":   {"count": 0, "amount": 0.0, "lines": []}}
        # Also aggregate per-partner totals for bucket ranking.
        y, m = et_now.year, et_now.month
        for _i in range(months):
            month_key = f"{y}-{m:02d}"
            partner_amounts = await _partner_amounts_for_month(month_key)
            docs = {d["partner_id"]: d async for d in
                    srv.db.collections.find({"month": month_key}).limit(1000)}
            for pid, info in partner_amounts.items():
                row = await _row_for_partner(month_key, pid, info,
                                              docs.get(pid), due_days, today)
                if row["pending"] > 0 and row["overdue_bucket"] in buckets:
                    b = buckets[row["overdue_bucket"]]
                    b["count"] += 1
                    b["amount"] = round(b["amount"] + row["pending"], 2)
                    b["lines"].append({
                        "partner_id": row["partner_id"],
                        "partner_name": row["partner_name"],
                        "month": row["month"],
                        "pending": row["pending"],
                        "days_overdue": row["days_overdue"],
                        "due_date": row["due_date"],
                    })
            m -= 1
            if m == 0: m = 12; y -= 1
        # Sort each bucket by pending descending.
        for b in buckets.values():
            b["lines"].sort(key=lambda x: -x["pending"])
        # Also expose top-level rollup per partner (all buckets combined).
        by_partner = {}
        for _key, b in buckets.items():
            for line in b["lines"]:
                pid = line["partner_id"]
                p = by_partner.setdefault(pid, {"partner_id": pid, "partner_name": line["partner_name"],
                                                 "total_pending": 0.0, "months_overdue": 0,
                                                 "max_days_overdue": 0})
                p["total_pending"] = round(p["total_pending"] + line["pending"], 2)
                p["months_overdue"] += 1
                p["max_days_overdue"] = max(p["max_days_overdue"], line["days_overdue"])
        top_partners = sorted(by_partner.values(), key=lambda x: -x["total_pending"])
        return {
            "due_days": due_days,
            "buckets": buckets,
            "top_partners": top_partners,
            "as_of": today.isoformat(),
        }

    @router.post("/collections/bulk-receive")
    async def bulk_receive(body: BulkReceiveInput, request: Request, _=auth):
        """Mark every partner-month invoice as fully received up through
        `through_month` (inclusive). Adds a synthetic payment covering each row's
        remaining pending balance so partial-payment history is preserved.

        Payment date = last day of the billing month. Reference =
        "BULK · marked received through <month>". Dry-run mode returns a summary
        without writing anything so the caller can confirm before commit.
        """
        if not re.match(r"^\d{4}-\d{2}$", body.through_month):
            raise HTTPException(status_code=400, detail="Invalid through_month")
        # Enumerate months from earliest partner activity up through target.
        y, mo = (int(x) for x in body.through_month.split("-")[:2])
        target_key = f"{y}-{mo:02d}"
        et_now = datetime.now(srv.BIZ_TZ)
        due_days = await _due_days_setting()
        today = et_now.date()
        # Sweep from 24 months prior to today up through target — covers real usage.
        start_y = et_now.year - 2
        start_m = et_now.month
        months = []
        cy, cm = start_y, start_m
        for _i in range(48):
            key = f"{cy}-{cm:02d}"
            months.append(key)
            if key == target_key:
                break
            cm += 1
            if cm == 13:
                cm = 1
                cy += 1
        if not months or months[-1] != target_key:
            # Target month is earlier than the sweep window → back-fill from scratch.
            months = []
            cy, cm = y - 2, mo
            for _i in range(48):
                key = f"{cy}-{cm:02d}"
                months.append(key)
                if key == target_key:
                    break
                cm += 1
                if cm == 13:
                    cm = 1
                    cy += 1

        actor = getattr(request.state, "user", None) or {}
        user_label = actor.get("email") or "system"
        now_iso = datetime.now(timezone.utc).isoformat()

        preview = []
        updated_partners = set()
        total_paid = 0.0
        rows_touched = 0

        for month_key in months:
            partner_amounts = await _partner_amounts_for_month(month_key)
            docs = {d["partner_id"]: d async for d in
                    srv.db.collections.find({"month": month_key}).limit(1000)}
            for pid, info in partner_amounts.items():
                row = await _row_for_partner(month_key, pid, info,
                                              docs.get(pid), due_days, today)
                pending = row["pending"]
                if pending <= 0:
                    continue
                pay_date = _last_day_of_month(month_key).isoformat()
                preview.append({
                    "partner_id": pid,
                    "partner_name": row["partner_name"],
                    "month": month_key,
                    "pending_before": pending,
                    "payment_date": pay_date,
                })
                total_paid = round(total_paid + pending, 2)
                rows_touched += 1
                updated_partners.add(pid)

                if not body.dry_run:
                    payment = {
                        "amount": float(pending),
                        "payment_date": pay_date,
                        "reference": f"BULK · marked received through {body.through_month}",
                        "notes": "Bulk mark-received action",
                        "recorded_by": user_label,
                        "recorded_at": now_iso,
                        "bulk_run": True,
                    }
                    await srv.db.collections.update_one(
                        {"partner_id": int(pid), "month": month_key},
                        {"$push": {"payments": payment},
                         "$set": {"updated_at": now_iso}},
                        upsert=True,
                    )

        result = {
            "dry_run": body.dry_run,
            "through_month": body.through_month,
            "months_swept": months,
            "rows_updated": rows_touched,
            "partners_updated": len(updated_partners),
            "total_marked_received": round(total_paid, 2),
            "preview": preview[:100],  # Cap the response payload.
            "preview_truncated": len(preview) > 100,
        }
        return result

    @router.get("/collections")
    async def list_collections(month: str = Query(None), partner_id: Optional[int] = Query(None),
                                status: Optional[str] = Query(None), search: Optional[str] = Query(None),
                                _=auth):
        if not month:
            et_now = datetime.now(srv.BIZ_TZ)
            month = f"{et_now.year}-{et_now.month:02d}"
        due_days = await _due_days_setting()
        today = datetime.now(srv.BIZ_TZ).date()
        partner_amounts = await _partner_amounts_for_month(month)
        # Fetch any existing collection docs for the month.
        docs = {d["partner_id"]: d async for d in
                srv.db.collections.find({"month": month}).limit(1000)}
        rows = []
        for pid, info in partner_amounts.items():
            if partner_id and int(pid) != int(partner_id):
                continue
            row = await _row_for_partner(month, pid, info, docs.get(pid), due_days, today)
            if search:
                s = search.lower()
                if (s not in (row["partner_name"] or "").lower()
                        and s not in str(row["partner_id"])):
                    continue
            if status and status != "all" and row["status"].lower() != status.lower():
                continue
            rows.append(row)
        # Sort: Pending & Partial first (outstanding at top), then by amount_due desc.
        status_order = {"Pending": 0, "Partial": 1, "Received": 2}
        rows.sort(key=lambda r: (status_order.get(r["status"], 3), -r["amount_due"]))
        # Summary
        total_due = round(sum(r["effective_amount_due"] for r in rows), 2)
        total_received = round(sum(r["amount_received"] for r in rows), 2)
        total_pending = round(total_due - total_received, 2)
        fully = sum(1 for r in rows if r["status"] == "Received")
        partial = sum(1 for r in rows if r["status"] == "Partial")
        pending = sum(1 for r in rows if r["status"] == "Pending")
        collection_pct = round(total_received / total_due * 100, 1) if total_due else 0.0
        # Overdue buckets — only unpaid balances count.
        buckets = {"30-59": {"count": 0, "amount": 0.0, "partners": []},
                   "60-89": {"count": 0, "amount": 0.0, "partners": []},
                   "90+":   {"count": 0, "amount": 0.0, "partners": []}}
        for r in rows:
            if r["pending"] > 0 and r["overdue_bucket"] in buckets:
                b = buckets[r["overdue_bucket"]]
                b["count"] += 1
                b["amount"] = round(b["amount"] + r["pending"], 2)
                b["partners"].append({"partner_id": r["partner_id"],
                                       "partner_name": r["partner_name"],
                                       "pending": r["pending"],
                                       "days_overdue": r["days_overdue"]})
        first = date(int(month.split("-")[0]), int(month.split("-")[1]), 1)
        return {
            "month": month,
            "month_label": first.strftime("%B %Y"),
            "rows": rows,
            "summary": {
                "total_partners": len(rows),
                "total_amount_due": total_due,
                "total_received": total_received,
                "total_pending": total_pending,
                "fully_received": fully,
                "partially_received": partial,
                "pending_collections": pending,
                "collection_pct": collection_pct,
                "due_days": due_days,
                "overdue_buckets": buckets,
            },
        }

    @router.get("/collections/settings")
    async def get_collections_settings(_=auth):
        due_days = await _due_days_setting()
        return {"due_days": due_days}

    @router.put("/collections/settings")
    async def update_collections_settings(body: SettingsInput, _=auth):
        due_days = int(body.due_days)
        await srv.db.collections_settings.update_one(
            {"_id": "global"},
            {"$set": {"due_days": due_days,
                       "updated_at": datetime.now(timezone.utc).isoformat()}},
            upsert=True,
        )
        return {"due_days": due_days}

    @router.put("/collections/due-date")
    async def set_partner_due_date(body: DueDateInput, _=auth):
        """Per-partner-month override for the invoice due date."""
        upd = {"updated_at": datetime.now(timezone.utc).isoformat()}
        if body.due_date is None or body.due_date == "":
            unset = {"due_date": ""}
            await srv.db.collections.update_one(
                {"partner_id": int(body.partner_id), "month": body.month},
                {"$unset": unset, "$set": upd},
                upsert=True,
            )
            return {"ok": True, "due_date": None}
        upd["due_date"] = body.due_date
        await srv.db.collections.update_one(
            {"partner_id": int(body.partner_id), "month": body.month},
            {"$set": upd},
            upsert=True,
        )
        return {"ok": True, "due_date": body.due_date}

    @router.get("/collections/export")
    async def export_collections_csv(month: str = Query(...), _=auth):
        """CSV export of the $ Received table + payment log for a month."""
        from starlette.responses import StreamingResponse  # noqa: PLC0415
        import csv, io  # noqa: PLC0415
        if not re.match(r"^\d{4}-\d{2}$", month):
            raise HTTPException(status_code=400, detail="Invalid month")
        due_days = await _due_days_setting()
        today = datetime.now(srv.BIZ_TZ).date()
        partner_amounts = await _partner_amounts_for_month(month)
        docs = {d["partner_id"]: d async for d in
                srv.db.collections.find({"month": month}).limit(1000)}
        rows = []
        for pid, info in partner_amounts.items():
            rows.append(await _row_for_partner(month, pid, info, docs.get(pid), due_days, today))
        rows.sort(key=lambda r: -r["effective_amount_due"])

        buf = io.StringIO()
        w = csv.writer(buf)
        # Section 1 — Summary table
        w.writerow([f"DealersLink · $ Received Report — {month}"])
        w.writerow([])
        w.writerow(["Partner ID", "Partner", "Locations", "Amount Due", "Adjustments",
                     "Effective Due", "Received", "Pending", "Status", "Due Date",
                     "Days Overdue", "Bucket", "Latest Payment"])
        for r in rows:
            w.writerow([
                r["partner_id"], r["partner_name"], r["location_count"],
                f"{r['amount_due']:.2f}", f"{r['adjustments_total']:.2f}",
                f"{r['effective_amount_due']:.2f}", f"{r['amount_received']:.2f}",
                f"{r['pending']:.2f}", r["status"], r["due_date"],
                r["days_overdue"], r["overdue_bucket"],
                r["latest_payment_date"] or "",
            ])
        # Section 2 — Payment log
        w.writerow([])
        w.writerow(["Payment Log"])
        w.writerow(["Partner", "Payment Date", "Amount", "Reference", "Notes", "Recorded By", "Recorded At"])
        for r in rows:
            for p in r.get("payments") or []:
                w.writerow([
                    r["partner_name"], p.get("payment_date") or "",
                    f"{float(p.get('amount') or 0):.2f}",
                    p.get("reference") or "", p.get("notes") or "",
                    p.get("recorded_by") or "", p.get("recorded_at") or "",
                ])
        # Section 3 — Adjustments log
        w.writerow([])
        w.writerow(["Adjustment Log"])
        w.writerow(["Partner", "When", "Amount", "Reason", "User"])
        for r in rows:
            for a in r.get("adjustments") or []:
                w.writerow([
                    r["partner_name"], a.get("at") or "",
                    f"{float(a.get('amount') or 0):.2f}",
                    a.get("reason") or "", a.get("user") or "",
                ])
        csv_bytes = buf.getvalue().encode("utf-8")
        fname = f"received_report_{month}.csv"
        return StreamingResponse(
            iter([csv_bytes]),
            media_type="text/csv",
            headers={"Content-Disposition": f'attachment; filename="{fname}"'},
        )

    @router.post("/collections/payment")
    async def record_payment(body: PaymentInput, current=auth):
        """Append a payment to the (partner, month) collection record.
        Payments are immutable — old records are never overwritten."""
        entry = {
            "amount": round(float(body.amount), 2),
            "payment_date": body.payment_date,
            "reference": body.reference or "",
            "notes": body.notes or "",
            "recorded_by": (current or {}).get("email"),
            "recorded_at": datetime.now(timezone.utc).isoformat(),
            "_id": str(ObjectId()),
        }
        now = datetime.now(timezone.utc).isoformat()
        await srv.db.collections.update_one(
            {"partner_id": int(body.partner_id), "month": body.month},
            {"$push": {"payments": entry},
             "$setOnInsert": {"created_at": now},
             "$set": {"updated_at": now}},
            upsert=True,
        )
        return {"ok": True, "payment": entry}

    @router.post("/collections/adjustment")
    async def record_adjustment(body: AdjustmentInput, current=auth):
        """Append a manual adjustment. Signed amount — negative reduces amount due
        (e.g. a discount/write-off). Adjustments never overwrite previous entries."""
        if not body.reason:
            raise HTTPException(status_code=400, detail="Reason is required")
        entry = {
            "amount": round(float(body.amount), 2),
            "reason": body.reason,
            "user": (current or {}).get("email"),
            "at": datetime.now(timezone.utc).isoformat(),
            "_id": str(ObjectId()),
        }
        now = datetime.now(timezone.utc).isoformat()
        await srv.db.collections.update_one(
            {"partner_id": int(body.partner_id), "month": body.month},
            {"$push": {"adjustments": entry},
             "$setOnInsert": {"created_at": now},
             "$set": {"updated_at": now}},
            upsert=True,
        )
        return {"ok": True, "adjustment": entry}

    @router.get("/collections/{partner_id}/history")
    async def partner_history(partner_id: int, months: int = Query(12, ge=1, le=60), _=auth):
        """Full monthly collection history for a partner (default: last 12 months)."""
        et_now = datetime.now(srv.BIZ_TZ)
        due_days = await _due_days_setting()
        today = et_now.date()
        history = []
        y, m = et_now.year, et_now.month
        for _i in range(months):
            month_key = f"{y}-{m:02d}"
            partner_amounts = await _partner_amounts_for_month(month_key)
            info = partner_amounts.get(int(partner_id))
            if info:
                doc = await srv.db.collections.find_one({"partner_id": int(partner_id),
                                                        "month": month_key})
                row = await _row_for_partner(month_key, partner_id, info, doc, due_days, today)
                history.append(row)
            # Step one month back.
            m -= 1
            if m == 0:
                m = 12; y -= 1
        # overall totals
        total_due = round(sum(h["effective_amount_due"] for h in history), 2)
        total_recv = round(sum(h["amount_received"] for h in history), 2)
        overall_pct = round(total_recv / total_due * 100, 1) if total_due else 0.0
        return {
            "partner_id": partner_id,
            "partner_name": history[0]["partner_name"] if history else None,
            "history": history,
            "overall": {
                "amount_due": total_due,
                "amount_received": total_recv,
                "collection_pct": overall_pct,
            },
        }


def init(app_router):
    _bind_routes()
    app_router.include_router(router)
