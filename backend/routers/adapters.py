"""Adapter (hardware) inventory CRUD + analytics routes.

Extracted from server.py to reduce monolith size. Adapter inventory is stored in
MongoDB (`db.adapter_inventory`) and contributes one-time "hardware" line items
to the monthly revenue engine (see `server._adapter_items_from_docs`).

Follows the same lazy-import pattern as `routers/reseller.py` to avoid circular
imports with `server.py`.
"""
from __future__ import annotations
import logging
from datetime import date, datetime, timezone
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field


logger = logging.getLogger(__name__)


def _srv():
    """Lazy import of the `server` module to avoid circular imports."""
    import server  # noqa: PLC0415
    return server


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def _resolve_adapter_entity(entity_type, entity_id):
    """Look up the display name (and partner, for locations) of an adapter's entity."""
    srv = _srv()
    if entity_type == "location":
        row = srv.fetch_one(
            """SELECT COALESCE(NULLIF(l.dba_name,''), l.legal_name, CONCAT('#', l.id)) name,
                      l.partner_id,
                      COALESCE(NULLIF(p.dba_name,''), p.legal_name) partner_name
               FROM locations l LEFT JOIN partners p ON l.partner_id=p.id WHERE l.id=%s""",
            [entity_id],
        )
        if not row:
            return None
        return {"entity_name": row["name"], "partner_id": row["partner_id"],
                "partner_name": row["partner_name"]}
    row = srv.fetch_one(
        """SELECT COALESCE(NULLIF(a.dba_name,''), a.legal_name, CONCAT('#', a.id)) name,
                  a.partner_id,
                  COALESCE(NULLIF(p.dba_name,''), p.legal_name) partner_name
           FROM accounts a LEFT JOIN partners p ON a.partner_id=p.id WHERE a.id=%s""",
        [entity_id],
    )
    if not row:
        return None
    return {"entity_name": row["name"], "partner_id": row["partner_id"],
            "partner_name": row["partner_name"]}


def _adapter_out(d):
    qty = int(d.get("quantity") or 0)
    price = float(d.get("unit_price") or 0)
    return {
        "id": str(d["_id"]), "month": d.get("month"),
        "entity_type": d.get("entity_type"), "entity_id": d.get("entity_id"),
        "entity_name": d.get("entity_name"), "partner_name": d.get("partner_name"),
        "quantity": qty, "unit_price": price, "revenue": round(qty * price, 2),
        "note": d.get("note") or "",
    }


# ---------------------------------------------------------------------------
# Pydantic models
# ---------------------------------------------------------------------------
class AdapterInput(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    entity_type: str  # "location" | "account"
    entity_id: int
    quantity: int = Field(ge=1)
    unit_price: float = Field(ge=0)
    note: Optional[str] = ""


# ---------------------------------------------------------------------------
# Routes
# ---------------------------------------------------------------------------
router = APIRouter()


def _bind_routes():
    global router
    router = APIRouter()
    srv = _srv()
    auth = Depends(srv.get_current_user)
    run_in_threadpool = srv.run_in_threadpool

    @router.get("/revenue/adapters")
    async def list_adapters(month: str = Query(None), _=auth):
        q = {"month": month} if month else {}
        docs = [d async for d in srv.db.adapter_inventory.find(q).sort("created_at", -1).limit(10000)]
        return {"items": [_adapter_out(d) for d in docs]}

    @router.get("/revenue/adapters/analytics")
    async def adapter_analytics(
        partner_id: int = Query(None),
        location_id: int = Query(None),
        _=auth,
    ):
        """Trailing 12 ET months of adapter units + revenue (respects partner/location filters)."""
        docs = [d async for d in srv.db.adapter_inventory.find({}).limit(10000)]
        et_now = datetime.now(srv.BIZ_TZ)
        keys, y, m = [], et_now.year, et_now.month
        for _i in range(12):
            d0 = date(y, m, 1)
            keys.append((f"{y}-{m:02d}", d0.strftime("%b %Y"), d0.strftime("%b")))
            y, m = (y - 1, 12) if m == 1 else (y, m - 1)
        keys.reverse()
        agg = {k: {"units": 0, "revenue": 0.0} for k, _l, _s in keys}
        for d in docs:
            it = srv._adapter_items_from_docs([d], partner_id, location_id)
            if not it:
                continue
            mk = d.get("month")
            if mk in agg:
                agg[mk]["units"] += int(d.get("quantity") or 0)
                agg[mk]["revenue"] = round(agg[mk]["revenue"] + it[0]["revenue"], 2)
        points = [{"month": k, "label": lbl, "short": sh,
                   "units": agg[k]["units"], "revenue": agg[k]["revenue"]} for k, lbl, sh in keys]
        return {
            "points": points,
            "total_units": sum(p["units"] for p in points),
            "total_revenue": round(sum(p["revenue"] for p in points), 2),
        }

    @router.post("/revenue/adapters")
    async def create_adapter(body: AdapterInput, _=auth):
        if body.entity_type not in ("location", "account"):
            raise HTTPException(status_code=400, detail="entity_type must be 'location' or 'account'")
        ent = await run_in_threadpool(_resolve_adapter_entity, body.entity_type, body.entity_id)
        if not ent:
            raise HTTPException(status_code=404, detail="Selected location/account not found")
        now = datetime.now(timezone.utc).isoformat()
        doc = {
            "month": body.month, "entity_type": body.entity_type, "entity_id": body.entity_id,
            "entity_name": ent["entity_name"], "partner_id": ent["partner_id"],
            "partner_name": ent["partner_name"],
            "quantity": int(body.quantity), "unit_price": float(body.unit_price),
            "note": (body.note or "").strip(), "created_at": now, "updated_at": now,
        }
        res = await srv.db.adapter_inventory.insert_one(doc)
        doc["_id"] = res.inserted_id
        return _adapter_out(doc)

    @router.put("/revenue/adapters/{adapter_id}")
    async def update_adapter(adapter_id: str, body: AdapterInput, _=auth):
        if body.entity_type not in ("location", "account"):
            raise HTTPException(status_code=400, detail="entity_type must be 'location' or 'account'")
        try:
            oid = ObjectId(adapter_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid id")
        ent = await run_in_threadpool(_resolve_adapter_entity, body.entity_type, body.entity_id)
        if not ent:
            raise HTTPException(status_code=404, detail="Selected location/account not found")
        upd = {
            "month": body.month, "entity_type": body.entity_type, "entity_id": body.entity_id,
            "entity_name": ent["entity_name"], "partner_id": ent["partner_id"],
            "partner_name": ent["partner_name"],
            "quantity": int(body.quantity), "unit_price": float(body.unit_price),
            "note": (body.note or "").strip(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        }
        r = await srv.db.adapter_inventory.update_one({"_id": oid}, {"$set": upd})
        if r.matched_count == 0:
            raise HTTPException(status_code=404, detail="Adapter entry not found")
        doc = await srv.db.adapter_inventory.find_one({"_id": oid})
        return _adapter_out(doc)

    @router.delete("/revenue/adapters/{adapter_id}")
    async def delete_adapter(adapter_id: str, _=auth):
        try:
            oid = ObjectId(adapter_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid id")
        r = await srv.db.adapter_inventory.delete_one({"_id": oid})
        if r.deleted_count == 0:
            raise HTTPException(status_code=404, detail="Adapter entry not found")
        return {"ok": True}


def init(app_router):
    _bind_routes()
    app_router.include_router(router)
