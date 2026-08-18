"""OBD Ultra inventory tracking.

The finance/ops team tracks in-hand OBD Ultra devices held by named holders (Parry,
Greg, Doug, Natasha) and shipments in transit ("On the way from RC"). Data lives in
Mongo (`obd_ultra_inventory`) — one document per holder with a `quantity`.
"""
from __future__ import annotations
import logging
from datetime import datetime, timezone
from typing import Optional

from bson import ObjectId
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field


logger = logging.getLogger(__name__)

# Fixed holder options (dropdown). New holders can be added via the "custom" free-text
# input on the frontend which just stores whatever the admin types.
DEFAULT_OBD_ULTRA_HOLDERS = ["Parry", "Greg", "Doug", "Natasha", "On the way from RC"]


def _srv():
    import server  # noqa: PLC0415
    return server


class OBDUltraInput(BaseModel):
    holder: str = Field(min_length=1)
    quantity: int = Field(ge=0)
    note: Optional[str] = ""


def _row_out(d):
    return {
        "id": str(d["_id"]),
        "holder": d.get("holder") or "",
        "quantity": int(d.get("quantity") or 0),
        "note": d.get("note") or "",
        "updated_at": d.get("updated_at"),
        "updated_by": d.get("updated_by"),
    }


async def _seed_defaults():
    """Ensure the 5 default holder rows exist with quantity 0 (idempotent)."""
    srv = _srv()
    for h in DEFAULT_OBD_ULTRA_HOLDERS:
        existing = await srv.db.obd_ultra_inventory.find_one({"holder": h})
        if existing:
            continue
        await srv.db.obd_ultra_inventory.insert_one({
            "holder": h,
            "quantity": 0,
            "note": "",
            "created_at": datetime.now(timezone.utc).isoformat(),
            "updated_at": datetime.now(timezone.utc).isoformat(),
        })


router = APIRouter()


def _bind_routes():
    global router
    router = APIRouter()
    srv = _srv()
    auth = Depends(srv.get_current_user)

    @router.get("/inventory/obd-ultra")
    async def list_obd_ultra(_=auth):
        await _seed_defaults()
        docs = [d async for d in srv.db.obd_ultra_inventory.find({}).sort("holder", 1).limit(500)]
        rows = [_row_out(d) for d in docs]
        total = sum(r["quantity"] for r in rows)
        return {"rows": rows, "total": total, "default_holders": DEFAULT_OBD_ULTRA_HOLDERS}

    @router.put("/inventory/obd-ultra/{row_id}")
    async def update_obd_ultra(row_id: str, body: OBDUltraInput, current=auth):
        try:
            oid = ObjectId(row_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid id")
        upd = {
            "holder": body.holder,
            "quantity": int(body.quantity),
            "note": body.note or "",
            "updated_at": datetime.now(timezone.utc).isoformat(),
            "updated_by": (current or {}).get("email"),
        }
        r = await srv.db.obd_ultra_inventory.update_one({"_id": oid}, {"$set": upd})
        if r.matched_count == 0:
            raise HTTPException(status_code=404, detail="Row not found")
        doc = await srv.db.obd_ultra_inventory.find_one({"_id": oid})
        return _row_out(doc)

    @router.post("/inventory/obd-ultra")
    async def create_obd_ultra(body: OBDUltraInput, current=auth):
        now = datetime.now(timezone.utc).isoformat()
        doc = {
            "holder": body.holder,
            "quantity": int(body.quantity),
            "note": body.note or "",
            "created_at": now,
            "updated_at": now,
            "updated_by": (current or {}).get("email"),
        }
        res = await srv.db.obd_ultra_inventory.insert_one(doc)
        doc["_id"] = res.inserted_id
        return _row_out(doc)

    @router.delete("/inventory/obd-ultra/{row_id}")
    async def delete_obd_ultra(row_id: str, _=auth):
        try:
            oid = ObjectId(row_id)
        except Exception:
            raise HTTPException(status_code=400, detail="Invalid id")
        r = await srv.db.obd_ultra_inventory.delete_one({"_id": oid})
        if r.deleted_count == 0:
            raise HTTPException(status_code=404, detail="Row not found")
        return {"ok": True}


def init(app_router):
    _bind_routes()
    app_router.include_router(router)
