from dotenv import load_dotenv
from pathlib import Path
import os

ROOT_DIR = Path(__file__).parent
load_dotenv(ROOT_DIR / '.env')

import logging
from typing import Optional
from datetime import datetime, timezone, timedelta, date
from zoneinfo import ZoneInfo
import calendar
from starlette.concurrency import run_in_threadpool

import time
import io
import re
import json
import bcrypt
import jwt
import pymysql
import pymysql.cursors
from dbutils.pooled_db import PooledDB
from fastapi import FastAPI, APIRouter, HTTPException, Depends, Query
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
from starlette.middleware.cors import CORSMiddleware
from starlette.responses import StreamingResponse
from motor.motor_asyncio import AsyncIOMotorClient
from pydantic import BaseModel

# ---------------------------------------------------------------------------
# Config / connections
# ---------------------------------------------------------------------------
mongo_url = os.environ['MONGO_URL']
mongo_client = AsyncIOMotorClient(mongo_url)
db = mongo_client[os.environ['DB_NAME']]

JWT_SECRET = os.environ['JWT_SECRET']
JWT_ALGORITHM = "HS256"

MYSQL_CFG = dict(
    host=os.environ['MYSQL_HOST'],
    port=int(os.environ['MYSQL_PORT']),
    user=os.environ['MYSQL_USER'],
    password=os.environ['MYSQL_PASSWORD'],
    database=os.environ['MYSQL_DB'],
    cursorclass=pymysql.cursors.DictCursor,
    connect_timeout=3,
    read_timeout=20,
    write_timeout=20,
    charset='utf8mb4',
)

MYSQL_POOL = None

# Optional SOCKS5 proxy: route DB traffic through a fixed-IP proxy so only the
# proxy's static IP needs whitelisting on RDS (instead of the rotating egress IP).
MYSQL_PROXY_HOST = os.environ.get('MYSQL_PROXY_HOST') or None
MYSQL_PROXY_PORT = int(os.environ['MYSQL_PROXY_PORT']) if os.environ.get('MYSQL_PROXY_PORT') else None
MYSQL_PROXY_USER = os.environ.get('MYSQL_PROXY_USER') or None
MYSQL_PROXY_PASSWORD = os.environ.get('MYSQL_PROXY_PASSWORD') or None


def _mysql_creator():
    """Create a pymysql connection. When a SOCKS5 proxy is configured, tunnel the
    TCP connection through it; otherwise connect directly."""
    if MYSQL_PROXY_HOST:
        import socks
        sock = socks.socksocket()
        sock.set_proxy(
            socks.SOCKS5, MYSQL_PROXY_HOST, MYSQL_PROXY_PORT,
            username=MYSQL_PROXY_USER, password=MYSQL_PROXY_PASSWORD,
        )
        sock.settimeout(MYSQL_CFG['connect_timeout'])
        sock.connect((MYSQL_CFG['host'], MYSQL_CFG['port']))
        conn = pymysql.connect(defer_connect=True, **MYSQL_CFG)
        conn.connect(sock)
        return conn
    return pymysql.connect(**MYSQL_CFG)


# DBUtils needs a threadsafety hint when the creator is a plain function.
_mysql_creator.threadsafety = 1


def get_pool():
    """Lazily create the connection pool so the backend always boots even if
    RDS is momentarily unreachable (avoids origin-down / Cloudflare 520)."""
    global MYSQL_POOL
    if MYSQL_POOL is None:
        MYSQL_POOL = PooledDB(
            creator=_mysql_creator,
            maxconnections=12,
            mincached=0,      # do NOT pre-open connections at startup
            maxcached=6,
            blocking=True,
            ping=1,           # check connection liveness before use
        )
    return MYSQL_POOL


def mysql_conn():
    return get_pool().connection()


def _run(sql, params, one):
    last_err = None
    for _attempt in range(2):
        try:
            conn = mysql_conn()
            try:
                with conn.cursor() as cur:
                    cur.execute(sql, params or ())
                    return cur.fetchone() if one else cur.fetchall()
            finally:
                conn.close()
        except pymysql.err.OperationalError as e:
            last_err = e
            time.sleep(0.15)
    raise last_err


def fetch_all(sql, params=None):
    return _run(sql, params, one=False)


def fetch_one(sql, params=None):
    return _run(sql, params, one=True)


# ---------------------------------------------------------------------------
# Auth helpers
# ---------------------------------------------------------------------------
def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode("utf-8"), bcrypt.gensalt()).decode("utf-8")


def verify_password(plain: str, hashed: str) -> bool:
    return bcrypt.checkpw(plain.encode("utf-8"), hashed.encode("utf-8"))


def create_access_token(user_id: str, email: str) -> str:
    payload = {
        "sub": user_id,
        "email": email,
        "exp": datetime.now(timezone.utc) + timedelta(hours=12),
        "type": "access",
    }
    return jwt.encode(payload, JWT_SECRET, algorithm=JWT_ALGORITHM)


bearer_scheme = HTTPBearer(auto_error=False)


def get_current_user(creds: HTTPAuthorizationCredentials = Depends(bearer_scheme)):
    if creds is None:
        raise HTTPException(status_code=401, detail="Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, JWT_SECRET, algorithms=[JWT_ALGORITHM])
        if payload.get("type") != "access":
            raise HTTPException(status_code=401, detail="Invalid token type")
        return {"id": payload["sub"], "email": payload["email"]}
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")


# ---------------------------------------------------------------------------
# App
# ---------------------------------------------------------------------------
app = FastAPI(title="CarDr Scan Intelligence")
api_router = APIRouter(prefix="/api")


@app.exception_handler(pymysql.err.MySQLError)
async def mysql_error_handler(request, exc):
    from starlette.responses import JSONResponse
    logging.getLogger(__name__).error("MySQL error on %s: %s", request.url.path, exc)
    return JSONResponse(status_code=503, content={"detail": "Database temporarily unavailable. Please retry."})


class LoginInput(BaseModel):
    email: str
    password: str


@api_router.get("/")
async def root():
    return {"message": "CarDr Scan Intelligence API"}


@api_router.post("/auth/login")
async def login(body: LoginInput):
    email = body.email.strip().lower()
    user = await db.users.find_one({"email": email})
    if not user or not verify_password(body.password, user["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password")
    token = create_access_token(str(user["_id"]), email)
    return {
        "access_token": token,
        "token_type": "bearer",
        "user": {"email": email, "name": user.get("name", "Admin")},
    }


@api_router.get("/auth/me")
async def me(user=Depends(get_current_user)):
    return {"email": user["email"], "name": "Admin"}


# ---------------------------------------------------------------------------
# Dashboard helpers
# ---------------------------------------------------------------------------
# Business timezone: `created` is stored in UTC; the CarDr product reports days
# in US Eastern (the `scan_date` text column is EDT). All period filtering and
# the default "today" are therefore evaluated in America/New_York.
BIZ_TZ = ZoneInfo("America/New_York")
ET_DATE = "DATE(CONVERT_TZ(s.created,'+00:00','America/New_York'))"
# Only real production scans count: not deleted, not demo.
NOT_DEMO = "s.is_deleted=0 AND s.is_demo_scan=0"
# App scans vs SDK scans. SDK = scans coming through an integrated partner SDK,
# identified by a non-empty partner_sdk_id. (These are flagged demo in the data,
# so the SDK count intentionally does NOT exclude demo — per business definition.)
APP_ONLY = "(s.partner_sdk_id IS NULL OR s.partner_sdk_id = 0)"
SDK_ONLY = "(s.partner_sdk_id IS NOT NULL AND s.partner_sdk_id <> 0)"
# Total scan volume = APP (real, non-demo) + SDK (partner SDK, demo-flagged in data).
TOTAL_FILTER = f"s.is_deleted=0 AND ({SDK_ONLY} OR ({APP_ONLY} AND s.is_demo_scan=0))"
# Diagnostic module filter -> maps a module key to a search term in the scans.modules
# JSON (the list of ECU modules scanned, e.g. "Transmission Control Module").
MODULE_MAP = {
    "transmission": "Transmission",
    "engine": "Engine Control",
    "abs": "Anti-Lock Brakes",
    "airbag": "Occupant Restraint",
    "body": "Body Control",
    "hvac": "HVAC",
    "steering": "Power Steering",
    "tpms": "TPMS",
}
REPORT_BASE_URL = os.environ.get("REPORT_BASE_URL", "https://prods.obdiq.com")

# Revenue: locations under certain partners are metered per scan rather than by their
# placeholder subscription_price (pending DB cleanup). Partner 10 = Manheim ($1.25/scan),
# Partner 9 = RB Global / IAA ($1.80/scan).
MANHEIM_PARTNER_ID = 10
RB_GLOBAL_PARTNER_ID = 9
METERED_PARTNER_RATES = {MANHEIM_PARTNER_ID: 1.25, RB_GLOBAL_PARTNER_ID: 1.80}
# Manheim code-clear revenue: each scan with code_cleared=1 under Manheim (all its
# locations) bills $1.05. Applies ONLY to the Manheim partner.
MANHEIM_CODE_CLEAR_RATE = 1.05
# Battery Cold Scan revenue: $1.05 for every scan where `coldscan_complete = 1`
# (regardless of partner — cross-partner battery-scan billing).
BATTERY_COLD_SCAN_RATE = 1.05
# America's Auto Auction plan "200 MIN PER MO 2.00 A SCAN" (plan_id 41): $200 base covers
# the first 100 scans, then $2/scan beyond 100. Billing cycle is a calendar month
# (1st of the month through the last day, inclusive).
MIN_USAGE_PLAN_ID = 41
MIN_USAGE_BASE = 200.0
MIN_USAGE_INCLUDED = 100
MIN_USAGE_OVERAGE_RATE = 2.0

# Mongo-backed subscription overrides for locations MySQL doesn't have a subscription
# row for (e.g. America's Auto Auction-Greer). Cached in memory; refreshed on demand.
_LOC_SUB_OVERRIDES_CACHE = {"docs": None, "ts": 0}
_LOC_SUB_OVERRIDES_TTL = 60  # seconds — short so admin edits reflect quickly


def _load_loc_sub_overrides_sync():
    """Sync fetch of location_subs_override docs. Called from threadpool contexts."""
    import time as _time
    now = _time.time()
    if _LOC_SUB_OVERRIDES_CACHE["docs"] is not None and now - _LOC_SUB_OVERRIDES_CACHE["ts"] < _LOC_SUB_OVERRIDES_TTL:
        return _LOC_SUB_OVERRIDES_CACHE["docs"]
    import pymongo as _pm
    _client = _pm.MongoClient(os.environ["MONGO_URL"])
    _db_sync = _client[os.environ["DB_NAME"]]
    docs = list(_db_sync.location_subs_override.find({"status": "active"}))
    _client.close()
    _LOC_SUB_OVERRIDES_CACHE["docs"] = docs
    _LOC_SUB_OVERRIDES_CACHE["ts"] = now
    return docs


def _invalidate_loc_sub_overrides_cache():
    _LOC_SUB_OVERRIDES_CACHE["docs"] = None
    _LOC_SUB_OVERRIDES_CACHE["ts"] = 0


def _overrides_for_month(month_str, partner_id=None, location_id=None):
    """Return active location_subs_override docs applicable to `month_str`."""
    y, m = (int(x) for x in month_str.split("-")[:2])
    month_last = date(y, m, calendar.monthrange(y, m)[1])
    month_first = date(y, m, 1)
    out = []
    for d in _load_loc_sub_overrides_sync():
        if partner_id and int(d.get("partner_id") or 0) != int(partner_id):
            continue
        if location_id and int(d.get("location_id") or 0) != int(location_id):
            continue
        try:
            sd = datetime.strptime(d.get("start_date", ""), "%Y-%m-%d").date()
        except Exception:
            sd = date(2000, 1, 1)
        ed_raw = d.get("end_date")
        try:
            ed = datetime.strptime(ed_raw, "%Y-%m-%d").date() if ed_raw else None
        except Exception:
            ed = None
        if sd > month_last:
            continue
        if ed and ed < month_first:
            continue
        out.append(d)
    return out



# IAA SDK scans (scans.partner_sdk_id -> partner_sdks.partner_name='IAA SDK') are billed
# at $1.80/scan and attributed to the RB Global partner. SDK scans are demo-flagged in the
# data, so the count intentionally does NOT exclude demo.
IAA_SDK_PARTNER_NAME = "IAA SDK"
IAA_SDK_RATE = 1.80
_IAA_SDK_IDS_CACHE = {"ids": None, "ts": 0}
# "Internal Testing Acc" partner — excluded from all revenue listing & calculations.
INTERNAL_TEST_PARTNER_ID = 2
# "Demo Scan Package" plan — excluded from all revenue listing & calculations.
DEMO_SCAN_PLAN_ID = 27
# DealersLink resells CarDr — its subscriptions are "Indirect" revenue (billed via DealersLink).
# Full reseller billing logic (commission tiers, special account pricing, monthly invoices)
# lives in `routers/reseller.py`.
DEALERSLINK_PARTNER_ID = 3


def _et_month_start_utc(months_back):
    """UTC datetime string for the start of the ET month `months_back` months ago.
    months_back=0 -> current month start, -1 -> next month start, 11 -> 11 months ago."""
    et_now = datetime.now(BIZ_TZ)
    total = (et_now.year * 12 + (et_now.month - 1)) - months_back
    y, mo = total // 12, total % 12 + 1
    start_et = datetime(y, mo, 1, tzinfo=BIZ_TZ)
    return start_et.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def date_bounds(from_date, to_date):
    """Convert an ET date range into a UTC [start, end) datetime range so queries
    filter on the indexed `created` column instead of DATE(CONVERT_TZ(...))."""
    today = datetime.now(BIZ_TZ).strftime("%Y-%m-%d")
    f = from_date or today
    t = to_date or today
    start = datetime.strptime(f, "%Y-%m-%d").replace(tzinfo=BIZ_TZ).astimezone(timezone.utc)
    end = (datetime.strptime(t, "%Y-%m-%d").replace(tzinfo=BIZ_TZ) + timedelta(days=1)).astimezone(timezone.utc)
    return start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S")


def period_where(extra=""):
    return f"{NOT_DEMO} AND s.created >= %s AND s.created < %s{extra}"


def _prior_window(from_date, to_date):
    """Given an ET date range, return the UTC [start,end) of the equal-length window
    immediately preceding it, plus the day count N."""
    today = datetime.now(BIZ_TZ).strftime("%Y-%m-%d")
    d0 = datetime.strptime(from_date or today, "%Y-%m-%d").date()
    d1 = datetime.strptime(to_date or today, "%Y-%m-%d").date()
    n = (d1 - d0).days + 1
    p1 = d0 - timedelta(days=1)
    p0 = p1 - timedelta(days=n - 1)
    start = datetime(p0.year, p0.month, p0.day, tzinfo=BIZ_TZ).astimezone(timezone.utc)
    end = (datetime(p1.year, p1.month, p1.day, tzinfo=BIZ_TZ) + timedelta(days=1)).astimezone(timezone.utc)
    return start.strftime("%Y-%m-%d %H:%M:%S"), end.strftime("%Y-%m-%d %H:%M:%S"), n


def _iaa_sdk_ids():
    """Cached list of partner_sdks ids for the IAA SDK channel (attributed to RB Global)."""
    now = time.time()
    if _IAA_SDK_IDS_CACHE["ids"] is not None and now - _IAA_SDK_IDS_CACHE["ts"] < 600:
        return _IAA_SDK_IDS_CACHE["ids"]
    rows = fetch_all("SELECT id FROM partner_sdks WHERE partner_name=%s AND is_deleted=0", [IAA_SDK_PARTNER_NAME])
    ids = [r["id"] for r in rows]
    _IAA_SDK_IDS_CACHE["ids"] = ids
    _IAA_SDK_IDS_CACHE["ts"] = now
    return ids


def base_filters(extra_partner=None, extra_account=None, extra_location=None, extra_user=None, module=None):
    """Return SQL WHERE clause fragment + params for optional dimension filters."""
    clauses, params = [], []
    if extra_partner:
        # RB Global - IAA's volume = its own partner scans PLUS the IAA SDK channel
        # (SDK scans carry partner_sdk_id but no partner_id). Attribute both to it,
        # mirroring the revenue logic, so the partner filter shows SDK scans too.
        if int(extra_partner) == RB_GLOBAL_PARTNER_ID and _iaa_sdk_ids():
            ids = _iaa_sdk_ids()
            ph = ",".join(["%s"] * len(ids))
            clauses.append(f"(s.partner_id = %s OR s.partner_sdk_id IN ({ph}))")
            params.append(extra_partner)
            params.extend(ids)
        else:
            clauses.append("s.partner_id = %s")
            params.append(extra_partner)
    if extra_account:
        clauses.append("s.account_id = %s")
        params.append(extra_account)
    if extra_location:
        clauses.append("s.location_id = %s")
        params.append(extra_location)
    if extra_user:
        clauses.append("s.user_id = %s")
        params.append(extra_user)
    if module and module in MODULE_MAP:
        clauses.append("CAST(s.modules AS CHAR) LIKE %s")
        params.append(f"%{MODULE_MAP[module]}%")
    return clauses, params


@api_router.get("/dashboard/stats")
def dashboard_stats(
    from_date: str = Query(None),
    to_date: str = Query(None),
    partner_id: int = Query(None),
    account_id: int = Query(None),
    location_id: int = Query(None),
    user_id: int = Query(None),
    module: str = Query(None),
    _=Depends(get_current_user),
):
    f, t = date_bounds(from_date, to_date)
    clauses, params = base_filters(partner_id, account_id, location_id, user_id, module)
    extra = (" AND " + " AND ".join(clauses)) if clauses else ""
    where = period_where(extra)
    period_params = [f, t] + params

    # 3-bucket split: pay-per-use (APP scans from metered partners like Manheim/RB Global),
    # subscription (APP scans from subscription partners), and SDK (partner_sdk_id set).
    # SDK is ALSO pay-per-use per billing config ($1.80/scan for RB Global IAA SDK), but
    # displayed separately on the dashboard.
    ppu_partners = list(METERED_PARTNER_RATES.keys())  # [10, 9]
    ppu_ph = ",".join(["%s"] * len(ppu_partners))
    counts = fetch_one(
        f"""SELECT
              SUM(CASE WHEN s.is_demo_scan=0 AND {APP_ONLY}
                       AND s.partner_id=%s THEN 1 ELSE 0 END) manheim_ppu,
              SUM(CASE WHEN s.is_demo_scan=0 AND {APP_ONLY}
                       AND s.partner_id=%s THEN 1 ELSE 0 END) rb_global_ppu,
              SUM(CASE WHEN s.is_demo_scan=0 AND {APP_ONLY}
                       AND (s.partner_id NOT IN ({ppu_ph}) OR s.partner_id IS NULL)
                       THEN 1 ELSE 0 END) subscription,
              SUM(CASE WHEN {SDK_ONLY} THEN 1 ELSE 0 END) sdk
            FROM scans s
            WHERE s.is_deleted=0 AND s.created >= %s AND s.created < %s{extra}""",
        [MANHEIM_PARTNER_ID, RB_GLOBAL_PARTNER_ID] + ppu_partners + period_params,
    )
    manheim_ppu = int(counts["manheim_ppu"] or 0)
    rb_global_ppu = int(counts["rb_global_ppu"] or 0)
    scans_ppu = manheim_ppu + rb_global_ppu
    scans_sub = int(counts["subscription"] or 0)
    scans_sdk = int(counts["sdk"] or 0)
    scans_app = scans_ppu + scans_sub  # combined APP bucket (legacy field)

    # Per-bucket estimated revenue (see Bucket Rate Cards on the Dashboard).
    #   PPU  = Manheim × $1.25 + RB Global × $1.80 (contractual per-scan)
    #   SDK  = SDK × $1.80 (RB Global IAA SDK contract)
    #   Sub  = subscription scans × retail per-scan approx (canonical $4.99/scan
    #          from the $499 / 100-scan package). Labeled as an estimate on the UI.
    rev_ppu = round(manheim_ppu * METERED_PARTNER_RATES[MANHEIM_PARTNER_ID]
                    + rb_global_ppu * METERED_PARTNER_RATES[RB_GLOBAL_PARTNER_ID], 2)
    rev_sdk = round(scans_sdk * METERED_PARTNER_RATES[RB_GLOBAL_PARTNER_ID], 2)
    rev_sub_est = round(scans_sub * 4.99, 2)
    # SCANS THIS MONTH = app scans in the current ET calendar month.
    month_start, month_end = _et_month_start_utc(0), _et_month_start_utc(-1)
    scans_month = fetch_one(
        f"""SELECT COUNT(*) c FROM scans s
            WHERE {TOTAL_FILTER} AND s.created >= %s AND s.created < %s{extra}""",
        [month_start, month_end] + params,
    )["c"]

    most_active = fetch_all(
        f"""SELECT s.location_id id, COALESCE(NULLIF(l.dba_name,''), l.legal_name, 'Unknown') name, COUNT(*) total
            FROM scans s LEFT JOIN locations l ON s.location_id=l.id
            WHERE {where} GROUP BY s.location_id ORDER BY total DESC LIMIT 10""",
        period_params,
    )

    # Per-location MoM delta vs the equal-length prior window (item 7).
    loc_ids = [r["id"] for r in most_active if r["id"] is not None]
    prior_loc = {}
    if loc_ids:
        p_start, p_end, _n = _prior_window(from_date, to_date)
        ph = ",".join(["%s"] * len(loc_ids))
        for r in fetch_all(
            f"""SELECT s.location_id id, COUNT(*) c FROM scans s
                WHERE {NOT_DEMO} AND s.location_id IN ({ph})
                  AND s.created >= %s AND s.created < %s{extra}
                GROUP BY s.location_id""",
            loc_ids + [p_start, p_end] + params,
        ):
            prior_loc[r["id"]] = int(r["c"])

    # Code-cleared scans + arbitration risk reports for the selected period/filters.
    code_cleared = fetch_one(
        f"""SELECT COUNT(*) c FROM scans s
            WHERE s.is_deleted=0 AND s.code_cleared=1 AND s.created >= %s AND s.created < %s{extra}""",
        period_params,
    )["c"]
    arbitration_reports = fetch_one(
        f"""SELECT COUNT(*) c FROM scan_abritrations a JOIN scans s ON a.scan_id=s.id
            WHERE a.is_deleted=0 AND s.is_deleted=0 AND s.created >= %s AND s.created < %s{extra}""",
        period_params,
    )["c"]

    return {
        "scans_period": int(scans_app),
        "scans_pay_per_use": int(scans_ppu),
        "scans_subscription": int(scans_sub),
        "scans_sdk": int(scans_sdk),
        "revenue_pay_per_use": rev_ppu,
        "revenue_subscription_est": rev_sub_est,
        "revenue_sdk": rev_sdk,
        "app_plus_sdk": int(scans_app) + int(scans_sdk),
        "scans_month": int(scans_month),
        "code_cleared": int(code_cleared),
        "arbitration_reports": int(arbitration_reports),
        "most_active_locations": [
            {"id": r["id"], "name": r["name"], "total": int(r["total"]),
             "mom_pct": (None if prior_loc.get(r["id"], 0) == 0
                         else round((int(r["total"]) - prior_loc[r["id"]]) / prior_loc[r["id"]] * 100, 1)),
             "is_new": prior_loc.get(r["id"], 0) == 0}
            for r in most_active
        ],
    }


def _period_comparison_mysql(from_date, to_date):
    """Daily current-vs-prior series (TOTAL = APP+SDK) plus summary stats."""
    today = datetime.now(BIZ_TZ).strftime("%Y-%m-%d")
    fd = from_date or today
    td = to_date or today
    d0 = datetime.strptime(fd, "%Y-%m-%d").date()
    d1 = datetime.strptime(td, "%Y-%m-%d").date()
    n = (d1 - d0).days + 1
    p0 = d0 - timedelta(days=n)
    cur_start, cur_end = date_bounds(fd, td)
    pri_start, pri_end, _n = _prior_window(fd, td)

    def by_date(a, b):
        return {str(r["d"]): int(r["c"]) for r in fetch_all(
            f"""SELECT {ET_DATE} d, COUNT(*) c FROM scans s
                WHERE {TOTAL_FILTER} AND s.created >= %s AND s.created < %s GROUP BY d""",
            [a, b],
        )}

    cur_map = by_date(cur_start, cur_end)
    pri_map = by_date(pri_start, pri_end)
    points = []
    for i in range(n):
        cd = d0 + timedelta(days=i)
        pd = p0 + timedelta(days=i)
        points.append({"label": cd.strftime("%b %d"),
                       "current": cur_map.get(str(cd), 0),
                       "prior": pri_map.get(str(pd), 0)})
    cur_total = sum(p["current"] for p in points)
    pri_total = sum(p["prior"] for p in points)
    best = max(points, key=lambda x: x["current"]) if points else None

    # Projected month-end from current ET calendar month-to-date.
    et_now = datetime.now(BIZ_TZ)
    m_start = et_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    now_u = et_now.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    mtd = int(fetch_one(
        f"SELECT COUNT(*) c FROM scans s WHERE {TOTAL_FILTER} AND s.created >= %s AND s.created < %s",
        [m_start, now_u],
    )["c"])
    dim = calendar.monthrange(et_now.year, et_now.month)[1]
    projected = round(mtd / et_now.day * dim) if et_now.day else mtd

    return {
        "points": points,
        "current_total": cur_total,
        "prior_total": pri_total,
        "growth_pct": None if pri_total == 0 else round((cur_total - pri_total) / pri_total * 100, 1),
        "best_day": {"label": best["label"], "value": best["current"]} if best else None,
        "daily_average": round(cur_total / n) if n else 0,
        "days": n,
        "mtd_scans": mtd,
        "projected_month_end": projected,
    }


@api_router.get("/dashboard/period-comparison")
async def period_comparison(
    from_date: str = Query(None),
    to_date: str = Query(None),
    _=Depends(get_current_user),
):
    data = await run_in_threadpool(_period_comparison_mysql, from_date, to_date)
    et_now = datetime.now(BIZ_TZ)
    mkey = f"{et_now.year}-{et_now.month:02d}"
    tdoc = await db.sales_targets.find_one({"month": mkey}) or {}
    monthly_target = int(tdoc.get("total_scans_target", 0) or 0)
    dim = calendar.monthrange(et_now.year, et_now.month)[1]
    data["monthly_target"] = monthly_target
    data["daily_target"] = round(monthly_target / dim) if dim else 0
    data["achievement_pct"] = (round(data["mtd_scans"] / monthly_target * 100, 1)
                               if monthly_target else None)
    return data


@api_router.get("/dashboard/scans-by-partner")
def scans_by_partner(
    from_date: str = Query(None),
    to_date: str = Query(None),
    account_id: int = Query(None),
    location_id: int = Query(None),
    user_id: int = Query(None),
    module: str = Query(None),
    _=Depends(get_current_user),
):
    f, t = date_bounds(from_date, to_date)
    clauses, params = base_filters(None, account_id, location_id, user_id, module)
    extra = (" AND " + " AND ".join(clauses)) if clauses else ""
    rows = fetch_all(
        f"""SELECT COALESCE(NULLIF(p.dba_name,''), p.legal_name, 'Direct / SDK') name, COUNT(*) total
            FROM scans s LEFT JOIN partners p ON s.partner_id=p.id
            WHERE {period_where(extra)}
            GROUP BY s.partner_id ORDER BY total DESC LIMIT 15""",
        [f, t] + params,
    )
    return [{"name": r["name"], "total": int(r["total"])} for r in rows]


@api_router.get("/dashboard/scans-by-location")
def scans_by_location(
    from_date: str = Query(None),
    to_date: str = Query(None),
    partner_id: int = Query(None),
    account_id: int = Query(None),
    user_id: int = Query(None),
    module: str = Query(None),
    _=Depends(get_current_user),
):
    f, t = date_bounds(from_date, to_date)
    clauses, params = base_filters(partner_id, account_id, None, user_id, module)
    extra = (" AND " + " AND ".join(clauses)) if clauses else ""
    rows = fetch_all(
        f"""SELECT COALESCE(NULLIF(l.dba_name,''), l.legal_name, 'Unknown') name, COUNT(*) total
            FROM scans s LEFT JOIN locations l ON s.location_id=l.id
            WHERE {period_where(extra)}
            GROUP BY s.location_id ORDER BY total DESC LIMIT 12""",
        [f, t] + params,
    )
    return [{"name": r["name"], "total": int(r["total"])} for r in rows]


@api_router.get("/dashboard/daily-trend")
def daily_trend(
    partner_id: int = Query(None),
    account_id: int = Query(None),
    location_id: int = Query(None),
    user_id: int = Query(None),
    module: str = Query(None),
    _=Depends(get_current_user),
):
    """Daily TOTAL (APP + SDK) scan volume for the current ET calendar month."""
    clauses, params = base_filters(partner_id, account_id, location_id, user_id, module)
    extra = (" AND " + " AND ".join(clauses)) if clauses else ""
    start, end = _et_month_start_utc(0), _et_month_start_utc(-1)
    rows = fetch_all(
        f"""SELECT {ET_DATE} d, COUNT(*) total
            FROM scans s
            WHERE {TOTAL_FILTER} AND s.created >= %s AND s.created < %s{extra}
            GROUP BY d ORDER BY d""",
        [start, end] + params,
    )
    return [
        {"date": r["d"].strftime("%Y-%m-%d"), "label": r["d"].strftime("%b %d"), "total": int(r["total"])}
        for r in rows
    ]


@api_router.get("/dashboard/monthly-trend")
def monthly_trend(
    partner_id: int = Query(None),
    account_id: int = Query(None),
    location_id: int = Query(None),
    user_id: int = Query(None),
    module: str = Query(None),
    _=Depends(get_current_user),
):
    """Monthly TOTAL (APP + SDK) scan volume for the last 12 ET calendar months."""
    clauses, params = base_filters(partner_id, account_id, location_id, user_id, module)
    extra = (" AND " + " AND ".join(clauses)) if clauses else ""
    start = _et_month_start_utc(11)
    rows = fetch_all(
        f"""SELECT DATE_FORMAT(CONVERT_TZ(s.created,'+00:00','America/New_York'),'%%Y-%%m') ym, COUNT(*) total
            FROM scans s
            WHERE {TOTAL_FILTER} AND s.created >= %s{extra}
            GROUP BY ym ORDER BY ym""",
        [start] + params,
    )
    out = []
    for r in rows:
        ym = r["ym"]
        label = datetime.strptime(ym, "%Y-%m").strftime("%b %Y")
        out.append({"month": ym, "label": label, "total": int(r["total"])})
    return out


@api_router.get("/dashboard/scans")
def scans_detail(
    from_date: str = Query(None),
    to_date: str = Query(None),
    partner_id: int = Query(None),
    account_id: int = Query(None),
    location_id: int = Query(None),
    user_id: int = Query(None),
    module: str = Query(None),
    search: str = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    _=Depends(get_current_user),
):
    f, t = date_bounds(from_date, to_date)
    clauses, params = base_filters(partner_id, account_id, location_id, user_id, module)
    if search:
        clauses.append("(s.vin_number LIKE %s OR s.make LIKE %s OR s.model LIKE %s OR s.year LIKE %s)")
        like = f"%{search}%"
        params += [like, like, like, like]
    extra = (" AND " + " AND ".join(clauses)) if clauses else ""
    where = period_where(extra)
    where_params = [f, t] + params

    total = fetch_one(f"SELECT COUNT(*) c FROM scans s WHERE {where}", where_params)["c"]
    offset = (page - 1) * page_size
    rows = fetch_all(
        f"""SELECT s.id scan_pk, s.scanId report_id, s.access_token,
                   CONVERT_TZ(s.created,'+00:00','America/New_York') created_et,
                   s.vin_number, s.year, s.make, s.model,
                   s.odometer, s.total_dtc_WOH total_codes, s.count_oem oem_codes,
                   s.count_generic generic_codes, s.code_cleared,
                   TRIM(CONCAT(COALESCE(u.first_name,''),' ',COALESCE(u.last_name,''))) username,
                   COALESCE(NULLIF(l.dba_name,''), l.legal_name) location_name,
                   COALESCE(NULLIF(p.dba_name,''), p.legal_name) partner_name,
                   a.com_arbi_risk_level arb_risk, a.applicable arb_applicable
            FROM scans s
            LEFT JOIN users u ON s.user_id=u.id
            LEFT JOIN locations l ON s.location_id=l.id
            LEFT JOIN partners p ON s.partner_id=p.id
            LEFT JOIN scan_abritrations a ON a.scan_id=s.id AND a.is_deleted=0
            WHERE {where}
            ORDER BY s.created DESC LIMIT %s OFFSET %s""",
        where_params + [page_size, offset],
    )
    items = []
    for r in rows:
        created = r["created_et"]
        rid = r["report_id"]
        tok = r["access_token"] or ""
        has_arb = bool(r["arb_applicable"]) or bool(r["arb_risk"])
        items.append({
            "report_id": rid,
            "scan_report_url": f"{REPORT_BASE_URL}/scan-report/{r['scan_pk']}?token={tok}",
            "arbitration_report_url": (f"{REPORT_BASE_URL}/arbitration-report/{r['scan_pk']}?token={tok}" if has_arb else None),
            "arb_risk": r["arb_risk"] or None,
            "datetime": created.strftime("%m-%d-%Y %I:%M %p") if created else "",
            "vin": r["vin_number"] or "",
            "vehicle": " ".join([x for x in [r["year"], r["make"], r["model"]] if x]).strip(),
            "mileage": r["odometer"] or "",
            "username": r["username"] or "",
            "location": r["location_name"] or "",
            "partner": r["partner_name"] or "Direct / SDK",
            "total_codes": int(r["total_codes"] or 0),
            "oem_codes": int(r["oem_codes"] or 0),
            "generic_codes": int(r["generic_codes"] or 0),
            "code_reset": bool(r["code_cleared"]),
        })
    return {"total": int(total), "page": page, "page_size": page_size, "items": items}


_FILTERS_CACHE = {"data": None, "ts": 0}


@api_router.get("/filters")
def filters(_=Depends(get_current_user)):
    import time as _t
    now = _t.time()
    if _FILTERS_CACHE["data"] and now - _FILTERS_CACHE["ts"] < 300:
        data = dict(_FILTERS_CACHE["data"])
        data["server_today"] = datetime.now(BIZ_TZ).strftime("%Y-%m-%d")
        return data
    partners = fetch_all(
        "SELECT id, COALESCE(NULLIF(dba_name,''), legal_name) name FROM partners WHERE is_deleted=0 ORDER BY name"
    )
    accounts = fetch_all(
        "SELECT id, COALESCE(NULLIF(dba_name,''), legal_name) name FROM accounts WHERE is_deleted=0 ORDER BY name"
    )
    locations = fetch_all(
        "SELECT id, COALESCE(NULLIF(dba_name,''), legal_name) name FROM locations WHERE is_deleted=0 ORDER BY name"
    )
    users = fetch_all(
        """SELECT id, TRIM(CONCAT(COALESCE(first_name,''),' ',COALESCE(last_name,''))) name
           FROM users WHERE is_deleted=0 AND (first_name IS NOT NULL OR last_name IS NOT NULL)
           ORDER BY name LIMIT 3000"""
    )
    clean = lambda rows: [{"id": r["id"], "name": (r["name"] or "").strip() or f"#{r['id']}"} for r in rows]
    data = {
        "partners": clean(partners),
        "accounts": clean(accounts),
        "locations": clean(locations),
        "users": clean(users),
        "modules": [
            {"id": "transmission", "name": "Transmission"},
            {"id": "engine", "name": "Engine"},
            {"id": "abs", "name": "ABS / Brakes"},
            {"id": "airbag", "name": "Airbag / Restraint"},
            {"id": "body", "name": "Body Control"},
            {"id": "hvac", "name": "HVAC"},
            {"id": "steering", "name": "Power Steering"},
            {"id": "tpms", "name": "TPMS"},
        ],
    }
    _FILTERS_CACHE["data"] = data
    _FILTERS_CACHE["ts"] = now
    out = dict(data)
    out["server_today"] = datetime.now(BIZ_TZ).strftime("%Y-%m-%d")
    return out


# --- DB health (live connection badge) ---
@api_router.get("/health/db")
def health_db():
    try:
        fetch_one("SELECT 1 AS ok")
        return {"status": "live"}
    except Exception as e:
        logger.warning("DB health check failed: %s", str(e)[:200])
        return {"status": "down"}


# --- Report this server's public egress IP (so the correct IP can be whitelisted on RDS) ---
@api_router.get("/health/egress-ip")
def egress_ip(_=Depends(get_current_user)):
    import urllib.request
    services = ["https://api.ipify.org", "https://checkip.amazonaws.com", "https://ifconfig.me/ip"]
    for url in services:
        try:
            with urllib.request.urlopen(url, timeout=5) as r:
                ip = r.read().decode().strip()
                if ip:
                    return {"egress_ip": ip, "source": url}
        except Exception:
            continue
    return {"egress_ip": None, "detail": "Could not determine egress IP"}


# --- Month-over-month scan change for a location ---
@api_router.get("/dashboard/mom-by-location")
def mom_by_location(location_id: int = Query(None), _=Depends(get_current_user)):
    # Month-to-date vs the SAME date range in the prior month (MTD vs prior MTD).
    et_now = datetime.now(BIZ_TZ)
    this_start_et = et_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elapsed = et_now - this_start_et
    last_start_et = (this_start_et - timedelta(days=1)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_end_et = last_start_et + elapsed

    def u(dt):
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    this_start, this_end = u(this_start_et), u(et_now)
    last_start, last_end = u(last_start_et), u(last_end_et)
    loc_clause, loc_params = "", []
    if location_id:
        loc_clause = " AND s.location_id = %s"
        loc_params = [location_id]

    def count(a, b):
        return fetch_one(
            f"SELECT COUNT(*) c FROM scans s WHERE {TOTAL_FILTER} AND s.created >= %s AND s.created < %s{loc_clause}",
            [a, b] + loc_params,
        )["c"]

    this_m = int(count(this_start, this_end))
    last_m = int(count(last_start, last_end))
    change = None if last_m == 0 else round((this_m - last_m) / last_m * 100, 1)

    name = "All Locations"
    if location_id:
        row = fetch_one(
            "SELECT COALESCE(NULLIF(dba_name,''), legal_name, CONCAT('#', id)) name FROM locations WHERE id=%s",
            [location_id],
        )
        if row:
            name = row["name"]

    day = et_now.day
    this_label = f"{et_now.strftime('%b %Y')} (1–{day})"
    last_label = f"{last_start_et.strftime('%b %Y')} (1–{day})"
    return {
        "location_name": name,
        "this_month": this_m, "last_month": last_m, "change_pct": change,
        "this_label": this_label, "last_label": last_label,
    }


# --- Manheim partner dedicated analytics (partner-level pull) ---
def _et_date_bounds(from_date, to_date):
    """Convert ET date strings (YYYY-MM-DD, inclusive) to UTC datetime-string bounds."""
    et_now = datetime.now(BIZ_TZ)
    fd = from_date or et_now.strftime("%Y-%m-%d")
    td = to_date or et_now.strftime("%Y-%m-%d")
    start_et = datetime.strptime(fd, "%Y-%m-%d").replace(tzinfo=BIZ_TZ)
    end_et = (datetime.strptime(td, "%Y-%m-%d") + timedelta(days=1)).replace(tzinfo=BIZ_TZ)
    return fd, td, start_et.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"), end_et.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


@api_router.get("/dashboard/manheim/overview")
def manheim_overview(from_date: str = Query(None), to_date: str = Query(None), _=Depends(get_current_user)):
    et_now = datetime.now(BIZ_TZ)
    rate = METERED_PARTNER_RATES[MANHEIM_PARTNER_ID]
    day_start = et_now.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    now_utc = et_now.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    today_scans = int(fetch_one(
        "SELECT COUNT(*) c FROM scans s WHERE s.partner_id=%s AND s.is_deleted=0 AND s.is_demo_scan=0 AND s.created>=%s AND s.created<%s",
        [MANHEIM_PARTNER_ID, day_start, now_utc],
    )["c"])

    fd, td, start_u, end_u = _et_date_bounds(from_date, to_date)
    active_locations = int(fetch_one(
        "SELECT COUNT(*) c FROM locations WHERE partner_id=%s AND is_active=1 AND is_demo_location=0",
        [MANHEIM_PARTNER_ID],
    )["c"])
    rows = fetch_all(
        """SELECT s.location_id id,
                  COALESCE(NULLIF(l.dba_name,''), l.legal_name, CONCAT('#', s.location_id)) name,
                  COUNT(*) scans
           FROM scans s JOIN locations l ON s.location_id=l.id
           WHERE s.partner_id=%s AND s.is_deleted=0 AND s.is_demo_scan=0
             AND s.created>=%s AND s.created<%s
           GROUP BY s.location_id ORDER BY scans DESC""",
        [MANHEIM_PARTNER_ID, start_u, end_u],
    )
    by_location = [{"id": r["id"], "name": r["name"], "scans": int(r["scans"]),
                    "revenue": round(int(r["scans"]) * rate, 2)} for r in rows]
    period_scans = sum(x["scans"] for x in by_location)

    code_cleared = int(fetch_one(
        """SELECT COUNT(*) c FROM scans s
           WHERE s.partner_id=%s AND s.is_deleted=0 AND s.is_demo_scan=0 AND s.code_cleared=1
             AND s.created>=%s AND s.created<%s""",
        [MANHEIM_PARTNER_ID, start_u, end_u],
    )["c"])
    arbitration_reports = int(fetch_one(
        """SELECT COUNT(*) c FROM scan_abritrations a JOIN scans s ON a.scan_id=s.id
           WHERE s.partner_id=%s AND a.is_deleted=0 AND s.is_deleted=0 AND s.is_demo_scan=0
             AND s.created>=%s AND s.created<%s""",
        [MANHEIM_PARTNER_ID, start_u, end_u],
    )["c"])

    return {
        "partner_name": "Manheim Auctions-COX",
        "rate": rate,
        "active_locations": active_locations,
        "today_scans": today_scans,
        "today_label": et_now.strftime("%b %d, %Y"),
        "from_date": fd, "to_date": td,
        "period_scans": period_scans,
        "period_revenue": round(period_scans * rate, 2),
        "code_cleared": code_cleared,
        "arbitration_reports": arbitration_reports,
        "by_location": by_location,
    }


@api_router.get("/dashboard/manheim/mtd-revenue")
def manheim_mtd_revenue(_=Depends(get_current_user)):
    et_now = datetime.now(BIZ_TZ)
    rate = METERED_PARTNER_RATES[MANHEIM_PARTNER_ID]
    this_start_et = et_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elapsed = et_now - this_start_et
    last_start_et = (this_start_et - timedelta(days=1)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_end_et = last_start_et + elapsed

    def u(dt):
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    def grp(a, b):
        return {r["id"]: int(r["c"]) for r in fetch_all(
            "SELECT s.location_id id, COUNT(*) c FROM scans s WHERE s.partner_id=%s AND s.is_deleted=0 AND s.is_demo_scan=0 AND s.created>=%s AND s.created<%s GROUP BY s.location_id",
            [MANHEIM_PARTNER_ID, a, b],
        )}

    this_c = grp(u(this_start_et), u(et_now))
    last_c = grp(u(last_start_et), u(last_end_et))
    ids = set(this_c) | set(last_c)
    names = {}
    if ids:
        ph = ",".join(["%s"] * len(ids))
        names = {r["id"]: r["name"] for r in fetch_all(
            f"SELECT id, COALESCE(NULLIF(dba_name,''), legal_name, CONCAT('#', id)) name FROM locations WHERE id IN ({ph})",
            list(ids),
        )}
    items = []
    for i in ids:
        ts, ls = this_c.get(i, 0), last_c.get(i, 0)
        change = None if ls == 0 else round((ts - ls) / ls * 100, 1)
        items.append({
            "id": i, "name": names.get(i, f"#{i}"),
            "this_scans": ts, "last_scans": ls,
            "this_revenue": round(ts * rate, 2), "last_revenue": round(ls * rate, 2),
            "change_pct": change,
        })
    items.sort(key=lambda x: -x["this_revenue"])
    day = et_now.day
    this_total = round(sum(x["this_revenue"] for x in items), 2)
    last_total = round(sum(x["last_revenue"] for x in items), 2)
    change_pct = None if last_total == 0 else round((this_total - last_total) / last_total * 100, 1)
    return {
        "this_label": f"{et_now.strftime('%b %Y')} (1–{day})",
        "last_label": f"{last_start_et.strftime('%b %Y')} (1–{day})",
        "this_total": this_total,
        "last_total": last_total,
        "change_pct": change_pct,
        "items": items,
    }


# --- Month-over-month growth ranking by location (month-to-date vs same range last month) ---
@api_router.get("/dashboard/mom-locations")
def mom_locations(limit: int = Query(10), _=Depends(get_current_user)):
    """Top & bottom locations by % growth: this month so far vs the same date
    range last month. Only ACTIVE locations are considered."""
    et_now = datetime.now(BIZ_TZ)
    this_start_et = et_now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elapsed = et_now - this_start_et
    last_start_et = (this_start_et - timedelta(days=1)).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0
    )
    last_end_et = last_start_et + elapsed

    def u(dt):
        return dt.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")

    this_start, this_end = u(this_start_et), u(et_now)
    last_start, last_end = u(last_start_et), u(last_end_et)

    rows = fetch_all(
        f"""SELECT s.location_id id,
                   COALESCE(NULLIF(l.dba_name,''), l.legal_name, CONCAT('#', s.location_id)) name,
                   SUM(CASE WHEN s.created >= %s AND s.created < %s THEN 1 ELSE 0 END) this_m,
                   SUM(CASE WHEN s.created >= %s AND s.created < %s THEN 1 ELSE 0 END) last_m
            FROM scans s
            JOIN locations l ON s.location_id = l.id
            WHERE {TOTAL_FILTER}
              AND l.is_active = 1
              AND ((s.created >= %s AND s.created < %s) OR (s.created >= %s AND s.created < %s))
            GROUP BY s.location_id
            HAVING this_m > 0 OR last_m > 0""",
        [this_start, this_end, last_start, last_end,
         this_start, this_end, last_start, last_end],
    )

    items = []
    for r in rows:
        this_m = int(r["this_m"] or 0)
        last_m = int(r["last_m"] or 0)
        is_new = last_m == 0 and this_m > 0
        change = None if last_m == 0 else round((this_m - last_m) / last_m * 100, 1)
        # sort metric: new locations rank as +inf growth
        metric = float("inf") if is_new else ((this_m - last_m) / last_m if last_m else 0.0)
        items.append({
            "id": r["id"], "name": r["name"],
            "this_month": this_m, "last_month": last_m,
            "change_pct": change, "is_new": is_new, "_m": metric,
        })

    top = sorted(items, key=lambda x: x["_m"], reverse=True)[:limit]
    bottom = sorted(items, key=lambda x: x["_m"])[:limit]
    for x in items:
        x.pop("_m", None)

    return {
        "this_label": et_now.strftime("%b %Y"),
        "last_label": last_start_et.strftime("%b %Y"),
        "as_of_day": et_now.day,
        "top": top,
        "bottom": bottom,
    }


# --- Revenue analytics (active subscriptions) ---
def _month_bounds(month_str):
    """Return (first_date, last_date, scan_start_utc, scan_end_utc) for an ET month."""
    et_now = datetime.now(BIZ_TZ)
    if month_str:
        y, m = (int(x) for x in month_str.split("-")[:2])
    else:
        y, m = et_now.year, et_now.month
    first = date(y, m, 1)
    last = date(y, m, calendar.monthrange(y, m)[1])
    start_utc = datetime(y, m, 1, tzinfo=BIZ_TZ).astimezone(timezone.utc)
    nm_y, nm_m = (y + 1, 1) if m == 12 else (y, m + 1)
    end_utc = datetime(nm_y, nm_m, 1, tzinfo=BIZ_TZ).astimezone(timezone.utc)
    return first, last, start_utc.strftime("%Y-%m-%d %H:%M:%S"), end_utc.strftime("%Y-%m-%d %H:%M:%S")


# Base filter for revenue-eligible subscriptions: active, not deleted, location-type,
# priced, tied to a non-demo location, excluding the Internal Testing partner and the
# Demo Scan Package plan.
REV_SUB_FILTER = (
    "s.status='active' AND s.is_active=1 AND s.is_deleted=0 "
    "AND s.subscription_type='location' AND s.subscription_price>0 AND l.is_demo_location=0 "
    f"AND (s.partner_id IS NULL OR s.partner_id <> {INTERNAL_TEST_PARTNER_ID}) "
    f"AND (s.plan_id IS NULL OR s.plan_id <> {DEMO_SCAN_PLAN_ID})"
)


@api_router.get("/dashboard/revenue/options")
def revenue_options(_=Depends(get_current_user)):
    partners = fetch_all(
        f"""SELECT s.partner_id id,
                   COALESCE(NULLIF(p.dba_name,''), p.legal_name, 'Direct') name,
                   COUNT(DISTINCT s.location_id) locations
            FROM subscriptions s
            JOIN locations l ON s.location_id=l.id
            LEFT JOIN partners p ON s.partner_id=p.id
            WHERE {REV_SUB_FILTER}
            GROUP BY s.partner_id ORDER BY locations DESC""",
    )
    locations = fetch_all(
        f"""SELECT s.location_id id, s.partner_id partner_id,
                   COALESCE(NULLIF(l.dba_name,''), l.legal_name, CONCAT('#', s.location_id)) name
            FROM subscriptions s JOIN locations l ON s.location_id=l.id
            WHERE {REV_SUB_FILTER}
            GROUP BY s.location_id, s.partner_id ORDER BY name""",
    )
    et_now = datetime.now(BIZ_TZ)
    months, y, m = [], et_now.year, et_now.month
    for _i in range(12):
        months.append({"value": f"{y}-{m:02d}", "label": date(y, m, 1).strftime("%B %Y")})
        y, m = (y - 1, 12) if m == 1 else (y, m - 1)
    partner_list = [{"id": r["id"], "name": r["name"], "locations": int(r["locations"])} for r in partners]
    location_list = [{"id": r["id"], "name": r["name"], "partner_id": r["partner_id"]} for r in locations]
    # RB Global has no location subscriptions but earns revenue via the IAA SDK channel and
    # per-scan metering on its locations — pull its locations from the locations table.
    rb = fetch_one("SELECT COALESCE(NULLIF(dba_name,''), legal_name) name FROM partners WHERE id=%s",
                   [RB_GLOBAL_PARTNER_ID])
    rb_locs = fetch_all(
        """SELECT id, COALESCE(NULLIF(dba_name,''), legal_name, CONCAT('#', id)) name
           FROM locations WHERE partner_id=%s AND is_demo_location=0 AND is_active=1 ORDER BY name""",
        [RB_GLOBAL_PARTNER_ID],
    )
    if not any(p["id"] == RB_GLOBAL_PARTNER_ID for p in partner_list) and rb:
        partner_list.append({"id": RB_GLOBAL_PARTNER_ID, "name": rb["name"], "locations": len(rb_locs)})
    existing_loc_ids = {l["id"] for l in location_list}
    for r in rb_locs:
        if r["id"] not in existing_loc_ids:
            location_list.append({"id": r["id"], "name": r["name"], "partner_id": RB_GLOBAL_PARTNER_ID})
    return {
        "partners": partner_list,
        "locations": location_list,
        "months": months,
    }


def _min_usage_cycle_bounds(year, month):
    """UTC [start, end) for the min+usage billing cycle for calendar-month (year, month):
    the 1st at 00:00 ET through the 1st of the next month at 00:00 ET."""
    ny, nm = (year + 1, 1) if month == 12 else (year, month + 1)
    start_et = datetime(year, month, 1, tzinfo=BIZ_TZ)
    end_et = datetime(ny, nm, 1, tzinfo=BIZ_TZ)
    return (start_et.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"),
            end_et.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S"))


def _min_usage_revenue(location_id, year, month):
    """Scans + revenue for a min+usage location over its calendar-month billing cycle."""
    s, e = _min_usage_cycle_bounds(year, month)
    row = fetch_one(
        """SELECT COUNT(*) c FROM scans s
           WHERE s.location_id=%s AND s.is_deleted=0 AND s.is_demo_scan=0
             AND s.created>=%s AND s.created<%s""",
        [location_id, s, e],
    )
    scans = int((row or {}).get("c") or 0)
    rev = round(MIN_USAGE_BASE + max(0, scans - MIN_USAGE_INCLUDED) * MIN_USAGE_OVERAGE_RATE, 2)
    return scans, rev


def _min_usage_cycle_label(year, month):
    """Human label for the min+usage billing cycle for calendar (year, month), e.g. 'Aug 1 – Aug 31'."""
    last = calendar.monthrange(year, month)[1]
    mon = date(year, month, 1).strftime('%b')
    return f"{mon} 1 – {mon} {last}"


def _build_revenue_items(month, partner_id, location_id):
    """Build per-line revenue items for one month. Returns (first_date, items)."""
    first, last, scan_start, scan_end = _month_bounds(month)
    extra, params = "", []
    if partner_id:
        extra += " AND s.partner_id=%s"; params.append(partner_id)
    if location_id:
        extra += " AND s.location_id=%s"; params.append(location_id)

    rows = fetch_all(
        f"""SELECT s.id, s.location_id, s.partner_id, s.plan_id, s.plan_name,
                   s.subscription_price, s.status, s.renew_date,
                   COALESCE(NULLIF(l.dba_name,''), l.legal_name, CONCAT('#', s.location_id)) loc_name,
                   COALESCE(NULLIF(p.dba_name,''), p.legal_name, 'Direct') partner_name
            FROM subscriptions s
            JOIN locations l ON s.location_id=l.id
            LEFT JOIN partners p ON s.partner_id=p.id
            WHERE {REV_SUB_FILTER}
              AND s.start_date <= %s AND (s.renew_date IS NULL OR s.renew_date >= %s){extra}""",
        [last, first] + params,
    )
    # Merge Mongo-backed subscription overrides for the same month. These represent
    # billing arrangements not captured in the MySQL subscriptions table
    # (e.g. America's Auto Auction-Greer added via MongoDB after the fact).
    existing_locs = {r["location_id"] for r in rows}
    for ov in _overrides_for_month(month, partner_id, location_id):
        if int(ov.get("location_id") or 0) in existing_locs:
            continue  # MySQL subscription takes precedence
        loc_row = fetch_one(
            """SELECT l.id location_id, l.partner_id,
                      COALESCE(NULLIF(l.dba_name,''), l.legal_name, CONCAT('#',l.id)) loc_name,
                      COALESCE(NULLIF(p.dba_name,''), p.legal_name, 'Direct') partner_name
                 FROM locations l LEFT JOIN partners p ON l.partner_id=p.id
                WHERE l.id=%s""",
            [int(ov["location_id"])],
        )
        if not loc_row:
            continue
        rows.append({
            "id": f"ov-{ov.get('_id')}",
            "location_id": loc_row["location_id"],
            "partner_id": loc_row["partner_id"],
            "plan_id": int(ov.get("plan_id") or 0),
            "plan_name": ov.get("plan_name") or "",
            "subscription_price": float(ov.get("subscription_price") or 0),
            "status": "active",
            "renew_date": None,
            "loc_name": loc_row["loc_name"],
            "partner_name": loc_row["partner_name"],
            "_override": True,
        })

    # Per-scan metered revenue for locations under metered partners (Manheim, RB Global).
    metered_locs = [r["location_id"] for r in rows
                    if r["partner_id"] in METERED_PARTNER_RATES and r["location_id"]]
    scan_counts = {}
    if metered_locs:
        ph = ",".join(["%s"] * len(metered_locs))
        sc = fetch_all(
            f"""SELECT s.location_id, COUNT(*) c FROM scans s
                WHERE s.is_deleted=0 AND s.is_demo_scan=0 AND s.location_id IN ({ph})
                  AND s.created >= %s AND s.created < %s GROUP BY s.location_id""",
            metered_locs + [scan_start, scan_end],
        )
        scan_counts = {r["location_id"]: int(r["c"]) for r in sc}

    items = []
    for r in rows:
        rate = METERED_PARTNER_RATES.get(r["partner_id"])
        if r["plan_id"] == MIN_USAGE_PLAN_ID:
            scans, rev = _min_usage_revenue(r["location_id"], first.year, first.month)
            metered = True
            billing = (f"${MIN_USAGE_BASE:g} min ({MIN_USAGE_INCLUDED} scans) "
                       f"+ ${MIN_USAGE_OVERAGE_RATE:g}/scan over · renews monthly")
            _last_day = calendar.monthrange(first.year, first.month)[1]
            renew_iso = date(first.year, first.month, _last_day).isoformat()
            cycle = _min_usage_cycle_label(first.year, first.month)
        elif rate is not None:
            scans = scan_counts.get(r["location_id"], 0)
            rev = round(scans * rate, 2)
            metered = True
            billing = f"${rate:g}/scan · usage-based"
            renew_iso = r["renew_date"].isoformat() if r["renew_date"] else None
            cycle = None
        else:
            scans, rev, metered = None, float(r["subscription_price"]), False
            billing = f"${float(r['subscription_price']):,.0f}/mo · subscription"
            renew_iso = r["renew_date"].isoformat() if r["renew_date"] else None
            cycle = None
        items.append({
            "id": r["id"], "location_id": r["location_id"], "location": r["loc_name"],
            "partner_id": r["partner_id"], "partner": r["partner_name"],
            "plan": r["plan_name"] or "Unknown", "status": r["status"],
            "price": float(r["subscription_price"]), "revenue": rev,
            "billing_model": billing,
            "scans": scans, "metered": metered,
            "renew_date": renew_iso, "cycle": cycle,
        })

    # RB Global (partner 9) has no subscriptions; its APP scans (partner_id=9, non-demo,
    # non-SDK) are metered per scan ($1.80/scan), grouped by location for display. Counted
    # by partner_id so the total matches the Dashboard's RB Global app count.
    if partner_id in (None, RB_GLOBAL_PARTNER_ID):
        rb_rate = METERED_PARTNER_RATES[RB_GLOBAL_PARTNER_ID]
        loc_extra, loc_params = "", []
        if location_id:
            loc_extra = " AND s.location_id=%s"; loc_params = [location_id]
        rb_name_row = fetch_one(
            "SELECT COALESCE(NULLIF(dba_name,''), legal_name) name FROM partners WHERE id=%s",
            [RB_GLOBAL_PARTNER_ID],
        )
        rb_name = (rb_name_row or {}).get("name") or "RB Global - IAA"
        rb_rows = fetch_all(
            f"""SELECT s.location_id location_id,
                       COALESCE(NULLIF(l.dba_name,''), l.legal_name, CONCAT('#', s.location_id), 'Unknown') loc_name,
                       COUNT(*) scans
                FROM scans s
                LEFT JOIN locations l ON s.location_id=l.id
                WHERE s.partner_id=%s AND s.is_deleted=0 AND s.is_demo_scan=0 AND {APP_ONLY}
                     AND s.created >= %s AND s.created < %s{loc_extra}
                GROUP BY s.location_id HAVING scans > 0""",
            [RB_GLOBAL_PARTNER_ID, scan_start, scan_end] + loc_params,
        )
        for r in rb_rows:
            sc = int(r["scans"])
            items.append({
                "id": f"rb-{r['location_id']}", "location_id": r["location_id"], "location": r["loc_name"],
                "partner_id": RB_GLOBAL_PARTNER_ID, "partner": rb_name,
                "plan": "IAA · per scan", "status": "active",
                "price": 0.0, "revenue": round(sc * rb_rate, 2),
                "billing_model": f"${rb_rate:g}/scan · usage-based",
                "scans": sc, "metered": True, "renew_date": None,
            })

    # IAA SDK channel revenue: scans via the IAA SDK (partner_sdk_id in partner_sdks where
    # partner_name='IAA SDK') at $1.80/scan, attributed to the RB Global partner. Shown only
    # when not filtered to a specific location and (no partner filter or RB Global selected).
    if not location_id and partner_id in (None, RB_GLOBAL_PARTNER_ID):
        sdk_ids = [r["id"] for r in fetch_all(
            "SELECT id FROM partner_sdks WHERE partner_name=%s AND is_deleted=0", [IAA_SDK_PARTNER_NAME]
        )]
        if sdk_ids:
            ph = ",".join(["%s"] * len(sdk_ids))
            sdk_scans = int((fetch_one(
                f"""SELECT COUNT(*) c FROM scans s
                    WHERE s.is_deleted=0 AND s.partner_sdk_id IN ({ph})
                      AND s.created >= %s AND s.created < %s""",
                sdk_ids + [scan_start, scan_end],
            ) or {}).get("c", 0))
            if sdk_scans > 0:
                rb = fetch_one("SELECT COALESCE(NULLIF(dba_name,''), legal_name) name FROM partners WHERE id=%s",
                               [RB_GLOBAL_PARTNER_ID])
                items.append({
                    "id": "iaa-sdk", "location_id": "iaa-sdk", "location": "IAA SDK (all locations)",
                    "partner_id": RB_GLOBAL_PARTNER_ID,
                    "partner": (rb or {}).get("name") or "RB Global - IAA",
                    "plan": "IAA SDK · per scan", "status": "active",
                    "price": 0.0, "revenue": round(sdk_scans * IAA_SDK_RATE, 2),
                    "billing_model": f"${IAA_SDK_RATE:g}/scan · usage-based",
                    "scans": sdk_scans, "metered": True, "renew_date": None,
                })

    return first, items


@api_router.get("/dashboard/revenue")
async def revenue(
    month: str = Query(None),
    partner_id: int = Query(None),
    location_id: int = Query(None),
    _=Depends(get_current_user),
):
    first, _l, _s, _e = _month_bounds(month)
    mkey = f"{first.year}-{first.month:02d}"
    prev_first = first.replace(day=1) - timedelta(days=1)
    prev_key = f"{prev_first.year}-{prev_first.month:02d}"
    adapters = [d async for d in db.adapter_inventory.find({"month": mkey}).limit(5000)]
    prev_adapters = [d async for d in db.adapter_inventory.find({"month": prev_key}).limit(5000)]
    # DealersLink reseller config (tiers + specials + plan→scan map) — used to compute the
    # commission on the indirect channel so we report NET CarDr revenue, not gross.
    from routers.reseller import _dealerlink_tiers, _plan_scan_map, _fetch_dealerlink_specials
    dl_tiers = await _dealerlink_tiers()
    dl_plans = await _plan_scan_map()
    dl_specials = await _fetch_dealerlink_specials(active_only=True)
    payload = await run_in_threadpool(
        _revenue_payload, month, partner_id, location_id,
        adapters, prev_adapters, dl_tiers, dl_plans, dl_specials,
    )

    # Sales-owner column (item 11): assignments stored in Mongo, keyed by entity.
    assigns = {d["entity"]: d.get("sales_owner", "") async for d in db.owner_assignments.find({}).limit(10000)}
    for it in payload["items"]:
        lid = it["location_id"]
        key = f"loc:{lid}" if isinstance(lid, int) else str(it["id"])
        it["sales_owner"] = assigns.get(key, "")

    # Target + gap + projected month-end. Compare against gross total_revenue (matches
    # the primary hero-card KPI).
    mkey = payload["month"]
    tdoc = await db.sales_targets.find_one({"month": mkey}) or {}
    target = float(tdoc.get("revenue_target", 0) or 0)
    total = payload["total_revenue"]
    payload["revenue_target"] = target
    payload["gap_to_target"] = round(target - total, 2)

    et_now = datetime.now(BIZ_TZ)
    if mkey == f"{et_now.year}-{et_now.month:02d}":
        dim = calendar.monthrange(et_now.year, et_now.month)[1]
        elapsed = et_now.day
        payload["projected_month_end"] = round(total / elapsed * dim, 2) if elapsed else total
    else:
        payload["projected_month_end"] = total

    owners_doc = await db.sales_owners.find_one({"_id": "owners"})
    payload["owners"] = owners_doc["names"] if owners_doc else list(DEFAULT_SALES_OWNERS)
    return payload


def _adapter_items_from_docs(docs, partner_id, location_id):
    """Convert MongoDB adapter_inventory docs into revenue line items (hardware, one-time).
    Honors the same partner/location filters as subscription items."""
    out = []
    for d in docs:
        etype = d.get("entity_type")
        eid = d.get("entity_id")
        pid = d.get("partner_id")
        if location_id and not (etype == "location" and eid == int(location_id)):
            continue
        if partner_id and pid != int(partner_id):
            continue
        qty = int(d.get("quantity") or 0)
        price = float(d.get("unit_price") or 0)
        rev = round(qty * price, 2)
        out.append({
            "id": f"adapter:{str(d['_id'])}",
            "location_id": f"adapter:{str(d['_id'])}",
            "location": d.get("entity_name") or "—",
            "partner_id": pid,
            "partner": d.get("partner_name") or "Direct",
            "plan": "Hardware / Adapter", "status": "one-time",
            "price": price, "revenue": rev,
            "billing_model": f"{qty} × ${price:g} · hardware",
            "scans": None, "metered": False, "is_adapter": True,
            "quantity": qty, "unit_price": price, "renew_date": None,
        })
    return out


def _code_clear_stats(scan_start, scan_end, partner_id, location_id):
    """Manheim code-clear revenue for a month window: scans with code_cleared=1 under the
    Manheim partner (all locations) @ $1.05. Returns (count, revenue). Non-Manheim partner
    filters yield zero (this stream is Manheim-only)."""
    if partner_id and int(partner_id) != MANHEIM_PARTNER_ID:
        return 0, 0.0
    lf, lp = "", []
    if location_id:
        lf = " AND s.location_id=%s"; lp = [location_id]
    row = fetch_one(
        f"""SELECT COUNT(*) c FROM scans s
            WHERE s.partner_id=%s AND s.code_cleared=1 AND s.is_deleted=0 AND s.is_demo_scan=0
              AND s.created>=%s AND s.created<%s{lf}""",
        [MANHEIM_PARTNER_ID, scan_start, scan_end] + lp,
    )
    cnt = int((row or {}).get("c") or 0)
    return cnt, round(cnt * MANHEIM_CODE_CLEAR_RATE, 2)


def _cold_scan_stats(scan_start, scan_end, partner_id, location_id):
    """Battery-cold-scan revenue for a month window: scans with `coldscan_complete=1`
    across all partners @ $1.05. Returns (count, revenue).

    The `coldscan_complete` column will be added to the `scans` table later — until
    then this function catches the "Unknown column" error and returns zero so the app
    stays healthy. Once the column is live, revenue automatically starts flowing."""
    pf, pp = "", []
    if partner_id:
        pf += " AND s.partner_id=%s"; pp.append(int(partner_id))
    if location_id:
        pf += " AND s.location_id=%s"; pp.append(int(location_id))
    try:
        row = fetch_one(
            f"""SELECT COUNT(*) c FROM scans s
                WHERE s.coldscan_complete=1 AND s.is_deleted=0 AND s.is_demo_scan=0
                  AND s.created>=%s AND s.created<%s{pf}""",
            [scan_start, scan_end] + pp,
        )
    except pymysql.err.OperationalError as ex:
        if ex.args and ex.args[0] == 1054:  # Unknown column — feature not deployed yet.
            return 0, 0.0
        raise
    cnt = int((row or {}).get("c") or 0)
    return cnt, round(cnt * BATTERY_COLD_SCAN_RATE, 2)


def _revenue_payload(month, partner_id, location_id, adapters=None, prev_adapters=None,
                     dl_tiers=None, dl_plans=None, dl_specials=None):
    first, items = _build_revenue_items(month, partner_id, location_id)
    _f, _l, scan_start, scan_end = _month_bounds(month)
    sub_total = round(sum(i["revenue"] for i in items), 2)
    loc_count = len({i["location_id"] for i in items})
    arpl = round(sub_total / loc_count, 2) if loc_count else 0.0

    # Adapter (hardware, one-time) revenue sourced from MongoDB for this month.
    adapter_items = _adapter_items_from_docs(adapters or [], partner_id, location_id)
    hardware_revenue = round(sum(i["revenue"] for i in adapter_items), 2)

    # Manheim code-clear revenue ($1.05 per code_cleared scan) for this month.
    cc_count, cc_revenue = _code_clear_stats(scan_start, scan_end, partner_id, location_id)
    # Battery Cold Scan revenue ($1.05 per coldscan_complete=1 scan, cross-partner).
    cold_count, cold_revenue = _cold_scan_stats(scan_start, scan_end, partner_id, location_id)

    total = round(sub_total + hardware_revenue + cc_revenue + cold_revenue, 2)

    # DealersLink reseller commission (indirect channel). We compute a full report but
    # only use its summary here — the frontend has a dedicated endpoint for the details.
    from routers.reseller import _build_dealerlink_report, DEFAULT_DEALERLINK_TIERS
    dl_tiers = dl_tiers or DEFAULT_DEALERLINK_TIERS
    dl_plans = dl_plans or {}
    dl_specials = dl_specials or []
    dl_report = _build_dealerlink_report(f"{first.year}-{first.month:02d}", dl_tiers, dl_plans, dl_specials)
    dl_gross = dl_report["summary"]["gross_revenue"]
    dl_commission = dl_report["summary"]["commission_dollars"]
    dl_net = dl_report["summary"]["net_cardr_revenue"]
    dl_ae = dl_report["summary"]["account_equivalents"]
    dl_rate = dl_report["summary"]["tier_rate"]
    dl_tier_label = dl_report["summary"]["tier_label"]
    # If the caller is filtered to a non-DealersLink partner, don't subtract commission
    # from that partner's revenue (the commission is only against the DL channel).
    if partner_id and int(partner_id) != DEALERSLINK_PARTNER_ID:
        dl_gross = dl_commission = dl_net = dl_ae = 0.0
    net_cardr_revenue = round(total - dl_commission, 2)

    # Previous month total for month-over-month comparison (incl. hardware + code clear
    # + DealersLink commission — MoM compares NET-to-NET so it isn't inflated by reseller gross).
    prev_first = first.replace(day=1) - timedelta(days=1)
    prev_month = f"{prev_first.year}-{prev_first.month:02d}"
    _, prev_items = _build_revenue_items(prev_month, partner_id, location_id)
    prev_adapter_items = _adapter_items_from_docs(prev_adapters or [], partner_id, location_id)
    _pf, _pl, p_start, p_end = _month_bounds(prev_month)
    _pcc_count, pcc_revenue = _code_clear_stats(p_start, p_end, partner_id, location_id)
    _pcold_count, pcold_revenue = _cold_scan_stats(p_start, p_end, partner_id, location_id)
    prev_gross = round(sum(i["revenue"] for i in prev_items)
                       + sum(i["revenue"] for i in prev_adapter_items)
                       + pcc_revenue + pcold_revenue, 2)
    prev_dl = _build_dealerlink_report(prev_month, dl_tiers, dl_plans, dl_specials)
    prev_dl_commission = prev_dl["summary"]["commission_dollars"]
    if partner_id and int(partner_id) != DEALERSLINK_PARTNER_ID:
        prev_dl_commission = 0.0
    prev_total = prev_gross  # gross prev
    prev_net = round(prev_gross - prev_dl_commission, 2)
    # MoM comparison uses gross (matches the Total Revenue hero card).
    change_pct = None if prev_total == 0 else round((total - prev_total) / prev_total * 100, 1)

    # Recurring (fixed subscription) vs Usage (metered) split (item 8) — subscriptions only.
    usage_revenue = round(sum(i["revenue"] for i in items if i.get("metered")), 2)
    recurring_revenue = round(sub_total - usage_revenue, 2)

    all_items = items + adapter_items

    # Billing-model breakdown (item 9): subscription / usage / hybrid (min+usage) / hardware.
    def category(i):
        if i.get("is_adapter"):
            return "hardware"
        if not i.get("metered"):
            return "subscription"
        if "min" in (i.get("billing_model") or "").lower():
            return "hybrid"
        return "usage"
    breakdown = {"subscription": 0.0, "usage": 0.0, "hybrid": 0.0, "hardware": 0.0}
    for i in all_items:
        breakdown[category(i)] += i["revenue"]
    billing_breakdown = [
        {"key": "subscription", "label": "Subscription", "sublabel": "fixed monthly",
         "value": round(breakdown["subscription"], 2)},
        {"key": "usage", "label": "Usage Only", "sublabel": "per scan · no minimum",
         "value": round(breakdown["usage"], 2)},
        {"key": "hybrid", "label": "Minimum + Usage", "sublabel": "hybrid",
         "value": round(breakdown["hybrid"], 2)},
        {"key": "hardware", "label": "Hardware / Adapters", "sublabel": "one-time",
         "value": round(breakdown["hardware"], 2)},
    ]

    # Direct vs Indirect (item 10): DealersLink is the Indirect channel. We use the
    # DealersLink report's own gross (which respects specials & overrides) so the indirect
    # figure matches the DealersLink Monthly Report. Direct = gross - indirect_gross.
    indirect_gross = round(dl_gross, 2)
    indirect_net = round(dl_net, 2)
    direct = round(total - indirect_gross, 2)

    def group(key):
        agg = {}
        for i in all_items:
            agg[i[key]] = agg.get(i[key], 0) + i["revenue"]
        return sorted(
            [{"name": k, "value": round(v, 2)} for k, v in agg.items()],
            key=lambda x: -x["value"],
        )

    return {
        "month": f"{first.year}-{first.month:02d}",
        "month_label": first.strftime("%B %Y"),
        "total_revenue": total,
        "net_cardr_revenue": net_cardr_revenue,
        "prev_total_revenue": prev_total,
        "prev_net_cardr_revenue": prev_net,
        "prev_month_label": prev_first.strftime("%B %Y"),
        "change_pct": change_pct,
        "recurring_revenue": recurring_revenue,
        "usage_revenue": usage_revenue,
        "hardware_revenue": hardware_revenue,
        "code_clear_revenue": cc_revenue,
        "code_clear_count": cc_count,
        "code_clear_rate": MANHEIM_CODE_CLEAR_RATE,
        "cold_scan_revenue": cold_revenue,
        "cold_scan_count": cold_count,
        "cold_scan_rate": BATTERY_COLD_SCAN_RATE,
        "billing_breakdown": billing_breakdown,
        "direct_revenue": direct,
        "indirect_revenue": indirect_net,
        "indirect_gross_revenue": indirect_gross,
        "dealerlink_gross_revenue": round(dl_gross, 2),
        "dealerlink_commission_dollars": round(dl_commission, 2),
        "dealerlink_commission_rate": dl_rate,
        "dealerlink_account_equivalents": dl_ae,
        "dealerlink_tier_label": dl_tier_label,
        "subscribed_locations": loc_count,
        "arpl": arpl,
        "by_plan": group("plan"),
        "by_partner": group("partner"),
        "top_locations": [{"name": i["location"], "value": i["revenue"]}
                          for i in sorted(all_items, key=lambda x: -x["revenue"])[:10]],
        "items": sorted(all_items, key=lambda x: -x["revenue"]),
    }


# --- Revenue trend (line graph): monthly within a year, or yearly totals ---
_REV_MONTH_TOTAL_CACHE = {}


def _month_revenue_total(month, partner_id, location_id):
    """Lean total-revenue computation for one month, mirroring _build_revenue_items but
    only returning the grand total. Past months are cached (immutable)."""
    cur = datetime.now(BIZ_TZ)
    is_current = month == f"{cur.year}-{cur.month:02d}"
    key = (month, partner_id, location_id)
    if not is_current and key in _REV_MONTH_TOTAL_CACHE:
        return _REV_MONTH_TOTAL_CACHE[key]

    first, last, scan_start, scan_end = _month_bounds(month)
    total = 0.0
    pf, params = "", []
    if partner_id:
        pf += " AND s.partner_id=%s"; params.append(partner_id)
    if location_id:
        pf += " AND s.location_id=%s"; params.append(location_id)

    metered_ids = ",".join(str(p) for p in METERED_PARTNER_RATES)
    # A) Non-metered subscription revenue (excludes the min+usage plan, billed in E).
    rowA = fetch_one(
        f"""SELECT COALESCE(SUM(s.subscription_price),0) t
            FROM subscriptions s JOIN locations l ON s.location_id=l.id
            WHERE {REV_SUB_FILTER} AND s.start_date<=%s AND (s.renew_date IS NULL OR s.renew_date>=%s)
              AND (s.partner_id IS NULL OR s.partner_id NOT IN ({metered_ids}))
              AND (s.plan_id IS NULL OR s.plan_id <> {MIN_USAGE_PLAN_ID}){pf}""",
        [last, first] + params,
    )
    total += float((rowA or {}).get("t") or 0)

    # B) Metered subscription partners (e.g. Manheim) — location scans * rate.
    for mp, rate in METERED_PARTNER_RATES.items():
        if mp == RB_GLOBAL_PARTNER_ID or (partner_id and partner_id != mp):
            continue
        lf, lp = "", []
        if location_id:
            lf = " AND s.location_id=%s"; lp = [location_id]
        rowB = fetch_one(
            f"""SELECT COUNT(sc.id) c
                FROM subscriptions s JOIN locations l ON s.location_id=l.id
                JOIN scans sc ON sc.location_id=s.location_id AND sc.is_deleted=0 AND sc.is_demo_scan=0
                     AND sc.created>=%s AND sc.created<%s
                WHERE {REV_SUB_FILTER} AND s.start_date<=%s AND (s.renew_date IS NULL OR s.renew_date>=%s)
                  AND s.partner_id=%s{lf}""",
            [scan_start, scan_end, last, first, mp] + lp,
        )
        total += int((rowB or {}).get("c") or 0) * rate

    # C) RB Global APP scans (partner_id=9, non-demo, non-SDK) * $1.80 — matches Dashboard.
    if partner_id in (None, RB_GLOBAL_PARTNER_ID):
        lf, lp = "", []
        if location_id:
            lf = " AND s.location_id=%s"; lp = [location_id]
        rowC = fetch_one(
            f"""SELECT COUNT(*) c FROM scans s
                WHERE s.partner_id=%s AND s.is_deleted=0 AND s.is_demo_scan=0 AND {APP_ONLY}
                  AND s.created>=%s AND s.created<%s{lf}""",
            [RB_GLOBAL_PARTNER_ID, scan_start, scan_end] + lp,
        )
        total += int((rowC or {}).get("c") or 0) * METERED_PARTNER_RATES[RB_GLOBAL_PARTNER_ID]

    # D) IAA SDK channel scans * $1.80 (no location).
    if not location_id and partner_id in (None, RB_GLOBAL_PARTNER_ID):
        sdk_ids = [r["id"] for r in fetch_all(
            "SELECT id FROM partner_sdks WHERE partner_name=%s AND is_deleted=0", [IAA_SDK_PARTNER_NAME]
        )]
        if sdk_ids:
            ph = ",".join(["%s"] * len(sdk_ids))
            rowD = fetch_one(
                f"""SELECT COUNT(*) c FROM scans s
                    WHERE s.is_deleted=0 AND s.partner_sdk_id IN ({ph})
                      AND s.created>=%s AND s.created<%s""",
                sdk_ids + [scan_start, scan_end],
            )
            total += int((rowD or {}).get("c") or 0) * IAA_SDK_RATE

    # E) Min+usage plan (America's Auto Auction, plan 41): $200 min + $2/scan over 100,
    # counted on the calendar-month billing cycle (1st through last day of the month).
    mu_extra, mu_params = "", []
    if partner_id:
        mu_extra += " AND s.partner_id=%s"; mu_params.append(partner_id)
    if location_id:
        mu_extra += " AND s.location_id=%s"; mu_params.append(location_id)
    mu_rows = fetch_all(
        f"""SELECT s.location_id FROM subscriptions s JOIN locations l ON s.location_id=l.id
            WHERE {REV_SUB_FILTER} AND s.start_date<=%s AND (s.renew_date IS NULL OR s.renew_date>=%s)
              AND s.plan_id=%s{mu_extra}""",
        [last, first, MIN_USAGE_PLAN_ID] + mu_params,
    )
    seen_mu = {r["location_id"] for r in mu_rows}
    _month_str = f"{first.year}-{first.month:02d}"
    for _ov in _overrides_for_month(_month_str, partner_id, location_id):
        if int(_ov.get("plan_id") or 0) != MIN_USAGE_PLAN_ID:
            continue
        _loc = int(_ov.get("location_id") or 0)
        if _loc and _loc not in seen_mu:
            mu_rows.append({"location_id": _loc})
            seen_mu.add(_loc)
    for r in mu_rows:
        total += _min_usage_revenue(r["location_id"], first.year, first.month)[1]

    total = round(total, 2)
    if not is_current:
        _REV_MONTH_TOTAL_CACHE[key] = total
    return total


REVENUE_DATA_START_YEAR = 2024


def _month_code_clear_revenue(month, partner_id, location_id):
    _f, _l, s, e = _month_bounds(month)
    return _code_clear_stats(s, e, partner_id, location_id)[1]


def _month_cold_scan_revenue(month, partner_id, location_id):
    _f, _l, s, e = _month_bounds(month)
    return _cold_scan_stats(s, e, partner_id, location_id)[1]


def _revenue_trend_points(mode, year, partner_id, location_id):
    cur = datetime.now(BIZ_TZ)
    years = list(range(REVENUE_DATA_START_YEAR, cur.year + 1))
    points = []
    if mode == "yearly":
        for y in years:
            last_m = cur.month if y == cur.year else 12
            tot = sum(_month_revenue_total(f"{y}-{m:02d}", partner_id, location_id)
                      + _month_code_clear_revenue(f"{y}-{m:02d}", partner_id, location_id)
                      for m in range(1, last_m + 1))
            points.append({"label": str(y), "key": str(y), "revenue": round(tot, 2)})
    else:
        y = year or cur.year
        last_m = cur.month if y == cur.year else 12
        for m in range(1, last_m + 1):
            mk = f"{y}-{m:02d}"
            points.append({
                "label": date(y, m, 1).strftime("%b"), "key": mk,
                "revenue": round(_month_revenue_total(mk, partner_id, location_id)
                                 + _month_code_clear_revenue(mk, partner_id, location_id), 2),
            })
    return {"mode": mode, "year": year or cur.year, "years": years, "points": points}


@api_router.get("/dashboard/revenue/trend")
async def revenue_trend(
    mode: str = Query("monthly"),
    year: int = Query(None),
    partner_id: int = Query(None),
    location_id: int = Query(None),
    _=Depends(get_current_user),
):
    base = await run_in_threadpool(_revenue_trend_points, mode, year, partner_id, location_id)
    # Fold in adapter (hardware) revenue per month from MongoDB.
    docs = [d async for d in db.adapter_inventory.find({}).limit(10000)]
    hw = {}
    for d in docs:
        it = _adapter_items_from_docs([d], partner_id, location_id)
        if not it:
            continue
        mk = d.get("month") or ""
        hw[mk] = round(hw.get(mk, 0) + it[0]["revenue"], 2)
    for p in base["points"]:
        k = p.pop("key")
        add = sum(v for mk, v in hw.items() if mk.startswith(k + "-")) if base["mode"] == "yearly" else hw.get(k, 0)
        p["revenue"] = round(p["revenue"] + add, 2)
    return base


@api_router.get("/dashboard/revenue/received")
async def revenue_received_trend(months: int = Query(12, ge=1, le=36), _=Depends(get_current_user)):
    """Monthly Revenue vs $ Received trend for the last N months.

    - `revenue` = gross monthly revenue (subscriptions + code-clear + battery-cold + hardware).
    - `received` = sum of collection payments recorded in Mongo for that month.
    - Months prior to July 2026 are treated as **received in full** (received = revenue) per
      finance policy — historic invoices predate the collections module."""
    et_now = datetime.now(BIZ_TZ)
    keys = []
    y, m = et_now.year, et_now.month
    for _i in range(months):
        keys.append(f"{y}-{m:02d}")
        m -= 1
        if m == 0:
            m = 12; y -= 1
    keys.reverse()

    # Live revenue per month (gross — includes subscriptions + code clear + cold scan).
    # Adapter hardware revenue is added below (single Mongo query for all months).
    revenues = {}
    for k in keys:
        base = await run_in_threadpool(_month_revenue_total, k, None, None)
        cc = await run_in_threadpool(_month_code_clear_revenue, k, None, None)
        cold = await run_in_threadpool(_month_cold_scan_revenue, k, None, None)
        revenues[k] = round(base + cc + cold, 2)

    # Adapter (hardware) revenue per month from Mongo.
    hw_docs = [d async for d in db.adapter_inventory.find({"month": {"$in": keys}}).limit(5000)]
    for d in hw_docs:
        it = _adapter_items_from_docs([d], None, None)
        if it and d.get("month") in revenues:
            revenues[d["month"]] = round(revenues[d["month"]] + it[0]["revenue"], 2)

    # Actual payments received per month from collections.
    docs = [d async for d in db.collections.find({"month": {"$in": keys}}).limit(2000)]
    received = {k: 0.0 for k in keys}
    for d in docs:
        mk = d.get("month")
        if mk not in received:
            continue
        for p in (d.get("payments") or []):
            received[mk] += float(p.get("amount") or 0)

    # Pre-July 2026 → treat as fully received (finance policy).
    points = []
    for k in keys:
        rev = float(revenues.get(k) or 0)
        rec = round(float(received.get(k) or 0), 2)
        if k < "2026-07":
            rec = round(rev, 2)
        y_, m_ = int(k[:4]), int(k[5:7])
        points.append({
            "month": k,
            "short": date(y_, m_, 1).strftime("%b '%y"),
            "revenue": round(rev, 2),
            "received": rec,
            "pending": round(max(0, rev - rec), 2),
        })
    return {"points": points}


# --- Adapter (hardware) inventory: one-time hardware sales stored in MongoDB ---
# Adapter (hardware) inventory: models, CRUD routes and helpers all live in
# `routers/adapters.py`. Import from there if you need `AdapterInput`,
# `_resolve_adapter_entity`, or `_adapter_out`.


class LocSubOverrideInput(BaseModel):
    location_id: int
    partner_id: int
    plan_id: int
    plan_name: str
    subscription_price: float
    start_date: str  # YYYY-MM-DD
    end_date: Optional[str] = None
    status: str = "active"
    note: Optional[str] = ""


@api_router.get("/revenue/location-overrides")
async def list_location_overrides(_=Depends(get_current_user)):
    docs = [d async for d in db.location_subs_override.find({}).sort("start_date", -1).limit(500)]
    for d in docs:
        d["_id"] = str(d["_id"])
    return {"items": docs}


@api_router.post("/revenue/location-overrides")
async def create_location_override(body: LocSubOverrideInput, _=Depends(get_current_user)):
    doc = body.dict()
    doc["created_at"] = datetime.now(timezone.utc).isoformat()
    res = await db.location_subs_override.insert_one(doc)
    _invalidate_loc_sub_overrides_cache()
    doc["_id"] = str(res.inserted_id)
    return doc


@api_router.delete("/revenue/location-overrides/{override_id}")
async def delete_location_override(override_id: str, _=Depends(get_current_user)):
    from bson import ObjectId as _OID
    try:
        oid = _OID(override_id)
    except Exception:
        raise HTTPException(status_code=400, detail="Invalid id")
    r = await db.location_subs_override.delete_one({"_id": oid})
    if r.deleted_count == 0:
        raise HTTPException(status_code=404, detail="Override not found")
    _invalidate_loc_sub_overrides_cache()
    return {"ok": True}


# --- Pivot explorer: aggregate scans by a chosen dimension (+ optional breakdown) ---
PIVOT_DIMS = {
    "location": "COALESCE(NULLIF(l.dba_name,''), l.legal_name, 'Unknown')",
    "partner": "COALESCE(NULLIF(p.dba_name,''), p.legal_name, 'Direct / SDK')",
    "account": "COALESCE(NULLIF(ac.dba_name,''), ac.legal_name, 'Unknown')",
    "user": "NULLIF(TRIM(CONCAT(COALESCE(u.first_name,''),' ',COALESCE(u.last_name,''))),'')",
    "make": "NULLIF(s.make,'')",
    "model": "NULLIF(s.model,'')",
    "year": "NULLIF(s.year,'')",
    "date": ET_DATE,
    "source": "CASE WHEN " + SDK_ONLY + " THEN 'SDK' ELSE 'APP' END",
    "code_reset": "CASE WHEN s.code_cleared=1 THEN 'Reset' ELSE 'No Reset' END",
}
PIVOT_JOINS = {
    "location": " LEFT JOIN locations l ON s.location_id=l.id",
    "partner": " LEFT JOIN partners p ON s.partner_id=p.id",
    "account": " LEFT JOIN accounts ac ON s.account_id=ac.id",
    "user": " LEFT JOIN users u ON s.user_id=u.id",
}
PIVOT_MEASURES = {
    "count": "COUNT(*)",
    "sum_codes": "COALESCE(SUM(s.total_dtc_WOH),0)",
    "cars_reset": "SUM(CASE WHEN s.code_cleared=1 THEN 1 ELSE 0 END)",
}


def _pivot_joins_for(*dims):
    seen, out = set(), ""
    for d in dims:
        if d in PIVOT_JOINS and d not in seen:
            out += PIVOT_JOINS[d]
            seen.add(d)
    return out


@api_router.get("/dashboard/pivot")
def pivot(
    dimension: str = Query(...),
    breakdown: str = Query(None),
    measure: str = Query("count"),
    from_date: str = Query(None),
    to_date: str = Query(None),
    _=Depends(get_current_user),
):
    if dimension not in PIVOT_DIMS:
        raise HTTPException(status_code=400, detail="Invalid dimension")
    if breakdown and breakdown not in PIVOT_DIMS:
        raise HTTPException(status_code=400, detail="Invalid breakdown")
    if measure not in PIVOT_MEASURES:
        raise HTTPException(status_code=400, detail="Invalid measure")
    if breakdown == dimension:
        breakdown = None

    f, t = date_bounds(from_date, to_date)
    dim_expr = PIVOT_DIMS[dimension]
    meas_expr = PIVOT_MEASURES[measure]
    joins = _pivot_joins_for(dimension, breakdown)
    where = f"{TOTAL_FILTER} AND s.created >= %s AND s.created < %s"

    if breakdown:
        bexpr = PIVOT_DIMS[breakdown]
        rows = fetch_all(
            f"""SELECT {dim_expr} k, {bexpr} series, {meas_expr} v
                FROM scans s{joins} WHERE {where}
                GROUP BY k, series ORDER BY v DESC LIMIT 400""",
            [f, t],
        )
        return {
            "dimension": dimension, "breakdown": breakdown, "measure": measure,
            "rows": [{"key": str(r["k"]) if r["k"] is not None else "—",
                       "series": str(r["series"]) if r["series"] is not None else "—",
                       "value": int(r["v"])} for r in rows],
        }
    rows = fetch_all(
        f"""SELECT {dim_expr} k, {meas_expr} v
            FROM scans s{joins} WHERE {where}
            GROUP BY k ORDER BY v DESC LIMIT 100""",
        [f, t],
    )
    return {
        "dimension": dimension, "breakdown": None, "measure": measure,
        "rows": [{"key": str(r["k"]) if r["k"] is not None else "—", "value": int(r["v"])} for r in rows],
    }


@api_router.get("/dashboard/pivot-drill")
def pivot_drill(
    dimension: str = Query(...),
    value: str = Query(...),
    breakdown: str = Query(None),
    bvalue: str = Query(None),
    from_date: str = Query(None),
    to_date: str = Query(None),
    page: int = Query(1, ge=1),
    page_size: int = Query(25, ge=1, le=100),
    _=Depends(get_current_user),
):
    if dimension not in PIVOT_DIMS:
        raise HTTPException(status_code=400, detail="Invalid dimension")
    f, t = date_bounds(from_date, to_date)
    joins = _pivot_joins_for(dimension, breakdown, "location", "partner", "user")
    where = f"{TOTAL_FILTER} AND s.created >= %s AND s.created < %s AND {PIVOT_DIMS[dimension]} = %s"
    params = [f, t, value]
    if breakdown and breakdown in PIVOT_DIMS and bvalue is not None:
        where += f" AND {PIVOT_DIMS[breakdown]} = %s"
        params.append(bvalue)

    total = fetch_one(f"SELECT COUNT(*) c FROM scans s{joins} WHERE {where}", params)["c"]
    offset = (page - 1) * page_size
    rows = fetch_all(
        f"""SELECT s.scanId report_id, CONVERT_TZ(s.created,'+00:00','America/New_York') created_et,
                   s.vin_number, s.year, s.make, s.model, s.odometer, s.total_dtc_WOH total_codes,
                   COALESCE(NULLIF(l.dba_name,''), l.legal_name) location_name,
                   COALESCE(NULLIF(p.dba_name,''), p.legal_name) partner_name,
                   TRIM(CONCAT(COALESCE(u.first_name,''),' ',COALESCE(u.last_name,''))) username
            FROM scans s{joins} WHERE {where}
            ORDER BY s.created DESC LIMIT %s OFFSET %s""",
        params + [page_size, offset],
    )
    items = [{
        "report_id": r["report_id"],
        "datetime": r["created_et"].strftime("%m-%d-%Y %I:%M %p") if r["created_et"] else "",
        "vin": r["vin_number"] or "",
        "vehicle": " ".join([x for x in [r["year"], r["make"], r["model"]] if x]).strip(),
        "mileage": r["odometer"] or "",
        "username": r["username"] or "",
        "location": r["location_name"] or "",
        "partner": r["partner_name"] or "Direct / SDK",
        "total_codes": int(r["total_codes"] or 0),
    } for r in rows]
    return {"total": int(total), "page": page, "page_size": page_size, "items": items}


# ---------------------------------------------------------------------------
# Sales tab (editable targets, demo tracking, pipeline) — write ops in MongoDB
# since the MySQL DB is read-only.
# ---------------------------------------------------------------------------
CODE_CLEAR_RATE = 1.0       # $1 per code clear
ARBITRATION_RATE = 3.0      # $3 per arbitration report
DEFAULT_SALES_OWNERS = ["Doug", "Natasha", "Greg", "Other"]
DEMO_STATUSES = ["Demo", "Trial", "Negotiation", "Converted", "Lost"]


class TargetsInput(BaseModel):
    total_scans_target: float = 0
    revenue_target: float = 0
    code_clear_revenue_target: float = 0
    arbitration_revenue_target: float = 0
    cold_scan_revenue_target: float = 0


class OwnerInput(BaseModel):
    name: str


class AccountMetaInput(BaseModel):
    sales_owner: Optional[str] = None
    status: Optional[str] = None
    target_scans: Optional[int] = None


def _sales_mysql(month):
    """All MySQL-side sales metrics for an ET month (run in a threadpool)."""
    first, _last, scan_start, scan_end = _month_bounds(month)

    code_cleared = int(fetch_one(
        """SELECT COUNT(*) c FROM scans s
           WHERE s.is_deleted=0 AND s.code_cleared=1 AND s.created>=%s AND s.created<%s""",
        [scan_start, scan_end],
    )["c"])
    arbitration = int(fetch_one(
        """SELECT COUNT(*) c FROM scan_abritrations a JOIN scans s ON a.scan_id=s.id
           WHERE a.is_deleted=0 AND s.is_deleted=0 AND s.created>=%s AND s.created<%s""",
        [scan_start, scan_end],
    )["c"])
    total_scans = int(fetch_one(
        f"SELECT COUNT(*) c FROM scans s WHERE {TOTAL_FILTER} AND s.created>=%s AND s.created<%s",
        [scan_start, scan_end],
    )["c"])
    scan_revenue = _month_revenue_total(month, None, None)

    demo_rows = fetch_all(
        """SELECT a.id id, COALESCE(NULLIF(a.dba_name,''), a.legal_name, CONCAT('#', a.id)) name,
                  COUNT(s.id) scans, MAX(s.created) last_activity
           FROM accounts a
           LEFT JOIN scans s ON s.account_id=a.id AND s.is_deleted=0
                AND s.created>=%s AND s.created<%s
           WHERE a.is_demo_account=1 AND a.is_deleted=0
           GROUP BY a.id ORDER BY scans DESC""",
        [scan_start, scan_end],
    )
    demos = []
    for r in demo_rows:
        la = r["last_activity"]
        la_str = None
        if la:
            la_str = la.replace(tzinfo=timezone.utc).astimezone(BIZ_TZ).strftime("%b %d, %Y")
        demos.append({"id": r["id"], "name": (r["name"] or "").strip(),
                      "scans": int(r["scans"] or 0), "last_activity": la_str})

    return {
        "month": month,
        "month_label": first.strftime("%B %Y"),
        "metrics": {
            "scan_revenue": round(scan_revenue, 2),
            "code_cleared": code_cleared,
            "code_clear_revenue": round(code_cleared * CODE_CLEAR_RATE, 2),
            "arbitration_reports": arbitration,
            "arbitration_revenue": round(arbitration * ARBITRATION_RATE, 2),
            "total_scans": total_scans,
        },
        "demos": demos,
    }


@api_router.get("/sales/overview")
async def sales_overview(month: str = Query(None), _=Depends(get_current_user)):
    first, _l, _s, _e = _month_bounds(month)
    mkey = f"{first.year}-{first.month:02d}"
    data = await run_in_threadpool(_sales_mysql, mkey)

    targets_doc = await db.sales_targets.find_one({"month": mkey}) or {}
    targets = {
        "total_scans_target": targets_doc.get("total_scans_target", 0),
        "revenue_target": targets_doc.get("revenue_target", 0),
        "code_clear_revenue_target": targets_doc.get("code_clear_revenue_target", 0),
        "arbitration_revenue_target": targets_doc.get("arbitration_revenue_target", 0),
        "cold_scan_revenue_target": targets_doc.get("cold_scan_revenue_target", 0),
    }

    meta = {d["account_id"]: d async for d in db.account_meta.find({}).limit(10000)}
    owners_doc = await db.sales_owners.find_one({"_id": "owners"})
    owners = owners_doc["names"] if owners_doc else list(DEFAULT_SALES_OWNERS)

    accounts, converted, pipeline = [], 0, []
    demo_scans_total = 0
    for d in data["demos"]:
        m = meta.get(d["id"], {})
        status = m.get("status") or "Demo"
        owner = m.get("sales_owner") or ""
        tgt = int(m.get("target_scans") or 0)
        demo_scans_total += d["scans"]
        if status == "Converted":
            converted += 1
        accounts.append({**d, "status": status, "owner": owner, "target_scans": tgt})
        if tgt > 0:
            pipeline.append({
                "id": d["id"], "name": d["name"], "current_scans": d["scans"],
                "target_scans": tgt, "owner": owner,
                "progress": round(min(d["scans"] / tgt * 100, 100), 1) if tgt else 0,
            })
    pipeline.sort(key=lambda x: -x["progress"])
    demo_count = len(accounts)

    return {
        "month": mkey,
        "month_label": data["month_label"],
        "targets": targets,
        "metrics": data["metrics"],
        "demo": {
            "demo_scans_mtd": demo_scans_total,
            "demo_account_count": demo_count,
            "converted_count": converted,
            "conversion_rate": round(converted / demo_count * 100, 1) if demo_count else 0,
            "accounts": accounts,
        },
        "pipeline": pipeline,
        "owners": owners,
        "statuses": DEMO_STATUSES,
    }


@api_router.put("/sales/targets")
async def save_targets(body: TargetsInput, month: str = Query(...), _=Depends(get_current_user)):
    await db.sales_targets.update_one(
        {"month": month},
        {"$set": {**body.dict(), "month": month, "updated_at": datetime.now(timezone.utc).isoformat()}},
        upsert=True,
    )
    return {"ok": True}


@api_router.get("/sales/owners")
async def get_owners(_=Depends(get_current_user)):
    doc = await db.sales_owners.find_one({"_id": "owners"})
    return {"owners": doc["names"] if doc else list(DEFAULT_SALES_OWNERS)}


@api_router.post("/sales/owners")
async def add_owner(body: OwnerInput, _=Depends(get_current_user)):
    name = body.name.strip()
    doc = await db.sales_owners.find_one({"_id": "owners"})
    names = doc["names"] if doc else list(DEFAULT_SALES_OWNERS)
    if name and name not in names:
        names.append(name)
    await db.sales_owners.update_one({"_id": "owners"}, {"$set": {"names": names}}, upsert=True)
    return {"owners": names}


@api_router.put("/sales/account-meta/{account_id}")
async def save_account_meta(account_id: int, body: AccountMetaInput, _=Depends(get_current_user)):
    upd = {k: v for k, v in body.dict().items() if v is not None}
    await db.account_meta.update_one(
        {"account_id": account_id}, {"$set": {**upd, "account_id": account_id}}, upsert=True
    )
    return {"ok": True}


class OwnerAssignInput(BaseModel):
    entity: str
    sales_owner: str


@api_router.get("/sales/owner-assignments")
async def get_owner_assignments(_=Depends(get_current_user)):
    return {"assignments": {d["entity"]: d.get("sales_owner", "")
                            async for d in db.owner_assignments.find({})}}


@api_router.put("/sales/owner-assignment")
async def put_owner_assignment(body: OwnerAssignInput, _=Depends(get_current_user)):
    await db.owner_assignments.update_one(
        {"entity": body.entity},
        {"$set": {"entity": body.entity, "sales_owner": body.sales_owner}},
        upsert=True,
    )
    return {"ok": True}


# ---------------------------------------------------------------------------
# Ask CarDr Data — secure NL data assistant (controlled query-template engine).
# Read-only, approved tables only, query logging, result limits, scope guard.
# The LLM (Emergent universal key) only classifies intent + writes the prose
# summary — it NEVER generates SQL.
# ---------------------------------------------------------------------------
EMERGENT_LLM_KEY = os.environ.get("EMERGENT_LLM_KEY")
DA_ROW_LIMIT = 50
DA_ACCT = "COALESCE(NULLIF(a.dba_name,''), a.legal_name, CONCAT('#', s.account_id))"
DA_LOC = "COALESCE(NULLIF(l.dba_name,''), l.legal_name, CONCAT('#', s.location_id))"
DA_OUT_OF_SCOPE = "This question is outside the approved CarDr data assistant scope."


class AssistantQuery(BaseModel):
    question: str
    date_range: Optional[str] = None


def _da_range(key):
    et = datetime.now(BIZ_TZ)
    today = et.date()
    s = lambda d: d.strftime("%Y-%m-%d")
    k = (key or "").lower().strip()
    if k in ("", "today"):
        return s(today), s(today), "today"
    if k == "yesterday":
        y = today - timedelta(days=1); return s(y), s(y), "yesterday"
    if k in ("this_week", "week"):
        st = today - timedelta(days=today.weekday()); return s(st), s(today), "this_week"
    if k in ("current_month", "this_month", "month", "mtd"):
        return s(today.replace(day=1)), s(today), "current_month"
    if k in ("last_month", "previous_month"):
        first = today.replace(day=1); le = first - timedelta(days=1); return s(le.replace(day=1)), s(le), "last_month"
    if k in ("this_quarter", "quarter"):
        q = (today.month - 1) // 3; return s(date(today.year, q * 3 + 1, 1)), s(today), "this_quarter"
    if k in ("this_year", "year", "ytd"):
        return s(date(today.year, 1, 1)), s(today), "this_year"
    if k in ("last_week", "previous_week"):
        ws = today - timedelta(days=today.weekday())
        le = ws - timedelta(days=1); ls = le - timedelta(days=6)
        return s(ls), s(le), "last_week"
    if k in ("last_quarter", "previous_quarter"):
        q = (today.month - 1) // 3
        qs = date(today.year, q * 3 + 1, 1)
        le = qs - timedelta(days=1); ls = le.replace(day=1)
        ls = date(le.year, (le.month - 1) // 3 * 3 + 1, 1)
        return s(ls), s(le), "last_quarter"
    if k in ("last_year", "previous_year"):
        return s(date(today.year - 1, 1, 1)), s(date(today.year - 1, 12, 31)), "last_year"
    return s(today.replace(day=1)), s(today), "current_month"


def _da_filter_clause(flt):
    """Build an SQL fragment + params + human scope label from a matched location/customer."""
    if flt and flt.get("loc_id"):
        return " AND s.location_id=%s", [flt["loc_id"]], f" at {flt['loc_name']}"
    if flt and flt.get("acc_id"):
        return " AND s.account_id=%s", [flt["acc_id"]], f" for {flt['acc_name']}"
    return "", [], ""


def _da_total_scans(s, e, flt=None):
    f, t = date_bounds(s, e)
    cl, cp, scope = _da_filter_clause(flt)
    r = fetch_one(
        f"""SELECT SUM(CASE WHEN s.is_demo_scan=0 AND {APP_ONLY} THEN 1 ELSE 0 END) app,
                   SUM(CASE WHEN {SDK_ONLY} THEN 1 ELSE 0 END) sdk
            FROM scans s WHERE s.is_deleted=0 AND s.created>=%s AND s.created<%s{cl}""", [f, t] + cp)
    app, sdk = int(r["app"] or 0), int(r["sdk"] or 0)
    total = app + sdk
    return {
        "answer_base": f"{total:,} total scans{scope} in this period ({app:,} APP + {sdk:,} SDK).",
        "metrics": {"total_scans": total, "app_scans": app, "sdk_scans": sdk},
        "table": [{"Type": "APP", "Scans": app}, {"Type": "SDK", "Scans": sdk}],
        "chart": {"type": "bar", "x_key": "Type", "y_key": "Scans", "title": "APP vs SDK"},
        "assumptions": ["Total = APP (non-demo) + SDK (partner-SDK). Days are US Eastern."],
    }


def _da_month_vs_last(s, e, flt=None):
    ms, me, _ = _da_range("current_month")
    ls, le, _ = _da_range("last_month")
    cur = _da_total_scans(ms, me, flt)["metrics"]["total_scans"]
    prev = _da_total_scans(ls, le, flt)["metrics"]["total_scans"]
    scope = _da_filter_clause(flt)[2]
    pct = None if prev == 0 else round((cur - prev) / prev * 100, 1)
    return {
        "answer_base": f"This month{scope}: {cur:,} scans vs last month: {prev:,}" + (f" ({'+' if pct>=0 else ''}{pct}% MoM)." if pct is not None else "."),
        "metrics": {"this_month": cur, "last_month": prev, "mom_pct": pct},
        "table": [{"Period": "Last Month", "Scans": prev}, {"Period": "This Month", "Scans": cur}],
        "chart": {"type": "bar", "x_key": "Period", "y_key": "Scans", "title": "This Month vs Last Month"},
        "assumptions": ["Compares full last calendar month vs current month-to-date (ET)."],
        "force_range": "current_month",
    }


def _da_top_customers(s, e, flt=None):
    f, t = date_bounds(s, e)
    cl, cp, scope = _da_filter_clause(flt)
    rows = fetch_all(
        f"""SELECT {DA_ACCT} name, COUNT(*) scans FROM scans s LEFT JOIN accounts a ON s.account_id=a.id
            WHERE {TOTAL_FILTER} AND s.created>=%s AND s.created<%s{cl}
            GROUP BY s.account_id ORDER BY scans DESC LIMIT 15""", [f, t] + cp)
    table = [{"Customer": r["name"], "Scans": int(r["scans"])} for r in rows]
    top = table[0] if table else None
    if scope and top:
        ans = f"{top['Customer']} had {sum(x['Scans'] for x in table):,} scans{scope}."
    elif top:
        ans = f"Top {len(table)} customers led by {top['Customer']} ({top['Scans']:,} scans)."
    else:
        ans = f"No customer scans{scope} in this period."
    return {
        "answer_base": ans,
        "metrics": {"customer_count": len(table)},
        "table": table,
        "chart": {"type": "bar", "x_key": "Customer", "y_key": "Scans", "title": "Top Customers by Scans"},
        "assumptions": ["Customer = account. Total scans (APP+SDK, non-demo APP)."],
    }


def _da_top_demo(s, e, flt=None):
    f, t = date_bounds(s, e)
    rows = fetch_all(
        f"""SELECT {DA_ACCT} name, COUNT(*) scans FROM scans s JOIN accounts a ON s.account_id=a.id
            WHERE a.is_demo_account=1 AND s.is_deleted=0 AND s.created>=%s AND s.created<%s
            GROUP BY s.account_id ORDER BY scans DESC LIMIT 15""", [f, t])
    table = [{"Demo Account": r["name"], "Scans": int(r["scans"])} for r in rows]
    return {
        "answer_base": (f"{table[0]['Demo Account']} had the most demo scans ({table[0]['Scans']:,})." if table else "No demo-account scans in this period."),
        "metrics": {"demo_accounts": len(table)},
        "table": table,
        "chart": {"type": "bar", "x_key": "Demo Account", "y_key": "Scans", "title": "Demo Accounts by Scans"},
        "assumptions": ["Demo accounts = accounts.is_demo_account = 1."],
    }


def _da_billable_by_customer(s, e, flt=None):
    f, t = date_bounds(s, e)
    cl, cp, scope = _da_filter_clause(flt)
    rows = fetch_all(
        f"""SELECT {DA_ACCT} name, COUNT(*) scans FROM scans s LEFT JOIN accounts a ON s.account_id=a.id
            WHERE {NOT_DEMO} AND (s.partner_id IS NULL OR s.partner_id<>{INTERNAL_TEST_PARTNER_ID})
              AND (a.is_demo_account=0 OR a.is_demo_account IS NULL)
              AND s.created>=%s AND s.created<%s{cl}
            GROUP BY s.account_id ORDER BY scans DESC LIMIT {DA_ROW_LIMIT}""", [f, t] + cp)
    table = [{"Customer": r["name"], "Billable Scans": int(r["scans"])} for r in rows]
    total = sum(r["Billable Scans"] for r in table)
    return {
        "answer_base": f"{total:,} billable scans{scope} across {len(table)} customer(s) in this period.",
        "metrics": {"billable_scans": total, "customers": len(table)},
        "table": table,
        "chart": {"type": "bar", "x_key": "Customer", "y_key": "Billable Scans", "title": "Billable Scans by Customer"},
        "assumptions": ["Billable = non-demo production scans, excluding the Internal Testing partner and demo accounts."],
    }


def _da_code_clears(s, e, flt=None):
    f, t = date_bounds(s, e)
    cl, cp, scope = _da_filter_clause(flt)
    rows = fetch_all(
        f"""SELECT {DA_LOC} loc, {DA_ACCT} cust, COUNT(*) clears
            FROM scans s LEFT JOIN locations l ON s.location_id=l.id LEFT JOIN accounts a ON s.account_id=a.id
            WHERE s.is_deleted=0 AND s.code_cleared=1 AND s.created>=%s AND s.created<%s{cl}
            GROUP BY s.location_id ORDER BY clears DESC LIMIT {DA_ROW_LIMIT}""", [f, t] + cp)
    table = [{"Location": (r["loc"] or "").strip(), "Customer": (r["cust"] or "").strip(),
              "Code Clears": int(r["clears"])} for r in rows]
    total = sum(r["Code Clears"] for r in table)
    return {
        "answer_base": f"{total:,} code clears{scope} (revenue ${total * CODE_CLEAR_RATE:,.0f} @ $1/clear).",
        "metrics": {"code_clears": total, "code_clear_revenue": round(total * CODE_CLEAR_RATE, 2)},
        "table": table,
        "chart": {"type": "bar", "x_key": "Location", "y_key": "Code Clears", "title": "Code Clears by Location"},
        "assumptions": ["Code clear = scans.code_cleared = 1, shown by location with its customer. Revenue billed at $1 per clear."],
    }


def _da_arbitration(s, e, flt=None):
    f, t = date_bounds(s, e)
    where, params = "", [f, t]
    scope = ""
    if flt and flt.get("loc_id"):
        where = " AND s.location_id=%s"; params.append(flt["loc_id"]); scope = f" for {flt['loc_name']}"
    elif flt and flt.get("acc_id"):
        where = " AND s.account_id=%s"; params.append(flt["acc_id"]); scope = f" for {flt['acc_name']}"
    cnt = int(fetch_one(
        f"""SELECT COUNT(*) c FROM scan_abritrations ar JOIN scans s ON ar.scan_id=s.id
            WHERE ar.is_deleted=0 AND s.is_deleted=0 AND s.created>=%s AND s.created<%s{where}""",
        params)["c"])
    rows = fetch_all(
        f"""SELECT {DA_LOC} loc, {DA_ACCT} cust, COUNT(*) reports
            FROM scan_abritrations ar JOIN scans s ON ar.scan_id=s.id
            LEFT JOIN locations l ON s.location_id=l.id LEFT JOIN accounts a ON s.account_id=a.id
            WHERE ar.is_deleted=0 AND s.is_deleted=0 AND s.created>=%s AND s.created<%s{where}
            GROUP BY s.location_id ORDER BY reports DESC LIMIT {DA_ROW_LIMIT}""", params)
    table = [{"Location": (r["loc"] or "").strip(), "Customer": (r["cust"] or "").strip(),
              "Reports": int(r["reports"])} for r in rows]
    return {
        "answer_base": f"{cnt:,} arbitration risk reports generated{scope} (revenue ${cnt * ARBITRATION_RATE:,.0f} @ $3/report).",
        "metrics": {"arbitration_reports": cnt, "arbitration_revenue": round(cnt * ARBITRATION_RATE, 2)},
        "table": table,
        "chart": {"type": "bar", "x_key": "Location", "y_key": "Reports", "title": "Arbitration Reports by Location"},
        "assumptions": ["Arbitration report = a scan_abritrations row, shown by location with its customer. Revenue billed at $3 per report."],
    }


def _da_scans_by_user(s, e, flt=None):
    f, t = date_bounds(s, e)
    where, params = "", [f, t]
    scope = ""
    if flt and flt.get("loc_id"):
        where = " AND s.location_id=%s"; params.append(flt["loc_id"]); scope = f" at {flt['loc_name']}"
    elif flt and flt.get("acc_id"):
        where = " AND s.account_id=%s"; params.append(flt["acc_id"]); scope = f" at {flt['acc_name']}"
    rows = fetch_all(
        f"""SELECT u.email login,
                   TRIM(CONCAT(COALESCE(u.first_name,''),' ',COALESCE(u.last_name,''))) name,
                   COUNT(*) scans
            FROM scans s JOIN users u ON s.user_id=u.id
            WHERE {NOT_DEMO}{where} AND s.created>=%s AND s.created<%s
            GROUP BY s.user_id ORDER BY scans DESC LIMIT {DA_ROW_LIMIT}""", params)
    table = [{"User": (r["name"] or "").strip() or r["login"], "Login": r["login"], "Scans": int(r["scans"])} for r in rows]
    total = sum(r["Scans"] for r in table)
    top = table[0] if table else None
    return {
        "answer_base": (f"{total:,} scans across {len(table)} users{scope}; top user {top['User']} ({top['Login']}) with {top['Scans']:,}." if top else f"No user scans found{scope}."),
        "metrics": {"users": len(table), "total_scans": total},
        "table": table,
        "chart": {"type": "bar", "x_key": "User", "y_key": "Scans", "title": "Scans by User (login)"},
        "assumptions": ["Per-user scans join scans.user_id → users (login = email). SDK scans have no user and are excluded."],
    }


def _da_scans_by_location(s, e, flt=None):
    f, t = date_bounds(s, e)
    cl, cp, scope = _da_filter_clause(flt)
    rows = fetch_all(
        f"""SELECT {DA_LOC} name, COUNT(*) scans FROM scans s LEFT JOIN locations l ON s.location_id=l.id
            WHERE {TOTAL_FILTER} AND s.created>=%s AND s.created<%s{cl}
            GROUP BY s.location_id ORDER BY scans DESC LIMIT {DA_ROW_LIMIT}""", [f, t] + cp)
    table = [{"Location": r["name"], "Scans": int(r["scans"])} for r in rows]
    total = sum(r["Scans"] for r in table)
    return {
        "answer_base": (f"{total:,} scans{scope} across {len(table)} location(s); top: {table[0]['Location']} ({table[0]['Scans']:,})." if table else f"No location scans{scope} in this period."),
        "metrics": {"locations": len(table), "total_scans": total},
        "table": table,
        "chart": {"type": "bar", "x_key": "Location", "y_key": "Scans", "title": "Scans by Location"},
        "assumptions": ["Total scans (APP+SDK) grouped by location."],
    }


def _da_projected_revenue(s, e, flt=None):
    et = datetime.now(BIZ_TZ)
    mkey = f"{et.year}-{et.month:02d}"
    total = _month_revenue_total(mkey, None, None)
    dim = calendar.monthrange(et.year, et.month)[1]
    projected = round(total / et.day * dim, 2) if et.day else total
    return {
        "answer_base": f"Revenue so far this month is ${total:,.0f}; projected month-end ${projected:,.0f}.",
        "metrics": {"revenue_mtd": total, "projected_month_end": projected, "days_elapsed": et.day, "days_in_month": dim},
        "table": [{"Metric": "Revenue MTD", "Value": total}, {"Metric": "Projected EOM", "Value": projected}],
        "chart": {"type": "bar", "x_key": "Metric", "y_key": "Value", "title": "Revenue: MTD vs Projected"},
        "assumptions": ["Projection = MTD / days elapsed × days in month. Manheim $1.25/scan, RB/IAA $1.85/scan, subscriptions at plan price; demo & internal excluded."],
        "force_range": "current_month",
    }


def _da_revenue_breakdown(s, e, flt=None):
    et = datetime.now(BIZ_TZ)
    mkey = f"{et.year}-{et.month:02d}"
    _first, items = _build_revenue_items(mkey, None, None)
    total = round(sum(i["revenue"] for i in items), 2)
    metered = round(sum(i["revenue"] for i in items if i.get("metered")), 2)
    recurring = round(total - metered, 2)
    ms, me, _ = _da_range("current_month")
    f, t = date_bounds(ms, me)
    clears = int(fetch_one("SELECT COUNT(*) c FROM scans s WHERE s.is_deleted=0 AND s.code_cleared=1 AND s.created>=%s AND s.created<%s", [f, t])["c"])
    arb = int(fetch_one("SELECT COUNT(*) c FROM scan_abritrations ar JOIN scans s ON ar.scan_id=s.id WHERE ar.is_deleted=0 AND s.is_deleted=0 AND s.created>=%s AND s.created<%s", [f, t])["c"])
    table = [
        {"Revenue Stream": "Scan / Subscription", "Amount": total},
        {"Revenue Stream": "Recurring (subscription)", "Amount": recurring},
        {"Revenue Stream": "Metered (usage)", "Amount": metered},
        {"Revenue Stream": "Code Clear ($1)", "Amount": round(clears * CODE_CLEAR_RATE, 2)},
        {"Revenue Stream": "Arbitration ($3)", "Amount": round(arb * ARBITRATION_RATE, 2)},
        {"Revenue Stream": "Adapter (sold)", "Amount": 0},
    ]
    return {
        "answer_base": f"This month: ${total:,.0f} scan/subscription revenue ({recurring:,.0f} recurring, {metered:,.0f} metered), plus ${clears*CODE_CLEAR_RATE:,.0f} code-clear and ${arb*ARBITRATION_RATE:,.0f} arbitration revenue.",
        "metrics": {"total_revenue": total, "recurring_revenue": recurring, "metered_revenue": metered,
                    "code_clear_revenue": round(clears * CODE_CLEAR_RATE, 2), "arbitration_revenue": round(arb * ARBITRATION_RATE, 2),
                    "adapter_revenue": None},
        "table": table,
        "chart": {"type": "bar", "x_key": "Revenue Stream", "y_key": "Amount", "title": "Revenue Breakdown"},
        "assumptions": ["Adapter revenue source is pending integration (shown as $0). Cold-scan revenue is not yet tracked."],
        "force_range": "current_month",
    }


def _da_declining_customers(s, e, flt=None):
    et = datetime.now(BIZ_TZ)
    this_start = et.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    elapsed = et - this_start
    last_start = (this_start - timedelta(days=1)).replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    last_end = last_start + elapsed
    u = lambda d: d.astimezone(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")
    rows = fetch_all(
        f"""SELECT {DA_ACCT} name,
                   SUM(CASE WHEN s.created>=%s AND s.created<%s THEN 1 ELSE 0 END) this_m,
                   SUM(CASE WHEN s.created>=%s AND s.created<%s THEN 1 ELSE 0 END) last_m
            FROM scans s LEFT JOIN accounts a ON s.account_id=a.id
            WHERE {TOTAL_FILTER} AND ((s.created>=%s AND s.created<%s) OR (s.created>=%s AND s.created<%s))
            GROUP BY s.account_id HAVING last_m>0""",
        [u(this_start), u(et), u(last_start), u(last_end), u(this_start), u(et), u(last_start), u(last_end)])
    decl = []
    for r in rows:
        tm, lm = int(r["this_m"]), int(r["last_m"])
        if tm < lm:
            decl.append({"Customer": r["name"], "This MTD": tm, "Last MTD": lm,
                         "Change %": round((tm - lm) / lm * 100, 1)})
    decl.sort(key=lambda x: x["Change %"])
    decl = decl[:DA_ROW_LIMIT]
    return {
        "answer_base": f"{len(decl)} customers show declining scan volume month-over-month (same date window)." + (f" Steepest: {decl[0]['Customer']} ({decl[0]['Change %']}%)." if decl else ""),
        "metrics": {"declining_customers": len(decl)},
        "table": decl,
        "chart": None,
        "assumptions": ["Compares this month-to-date vs the same date window last month (ET)."],
        "force_range": "current_month",
    }


def _da_cold_scans(s, e, flt=None):
    return {
        "answer_base": "Cold scan tracking is coming soon — this metric will be available once cold-scan data lands in the database.",
        "metrics": {"cold_scans": None},
        "table": [],
        "chart": None,
        "assumptions": ["Cold scan count is not yet tracked in the current dataset (coming soon)."],
        "coming_soon": True,
    }


def _da_adapter_revenue(s, e, flt=None):
    return {
        "answer_base": "Adapter (sold) revenue source is pending integration — once the adapter sales table is connected this will report units sold and revenue.",
        "metrics": {"adapter_revenue": None},
        "table": [],
        "chart": None,
        "assumptions": ["Adapter revenue data source is not yet wired into this dataset (pending)."],
        "coming_soon": True,
    }


DA_INTENTS = {
    "total_scans": {"label": "Total scans", "fn": _da_total_scans, "default_range": "today",
        "kw": ["how many scans", "total scans", "scans completed", "scans today", "app scans", "sdk scans", "number of scans"],
        "def": "Total = APP (non-demo) + SDK (partner-SDK) scans, ET day boundaries."},
    "month_vs_last": {"label": "Scans this month vs last month", "fn": _da_month_vs_last, "default_range": "current_month",
        "kw": ["this month versus last", "this month vs last", "month over month", "compare month", "scans this month versus"],
        "def": "Current month-to-date vs full prior calendar month."},
    "top_customers": {"label": "Top customers by scans", "fn": _da_top_customers, "default_range": "current_month",
        "kw": ["top customers", "top 15 customers", "customers by scan", "biggest customers", "customer scan volume"],
        "def": "Customers ranked by total scan count (customer = account)."},
    "top_demo": {"label": "Demo accounts with most scans", "fn": _da_top_demo, "default_range": "current_month",
        "kw": ["demo accounts", "demo account had", "demo scans", "which demo"],
        "def": "Accounts flagged is_demo_account, ranked by scans."},
    "billable_by_customer": {"label": "Billable scans by customer", "fn": _da_billable_by_customer, "default_range": "current_month",
        "kw": ["billable scans", "billable by customer", "billable scan"],
        "def": "Non-demo production scans (excl. internal test & demo accounts) by customer."},
    "code_clears": {"label": "Code clears by customer", "fn": _da_code_clears, "default_range": "current_month",
        "kw": ["code clears", "code clear", "codes cleared", "clears by customer"],
        "def": "scans.code_cleared = 1, billed $1 per clear."},
    "arbitration": {"label": "Arbitration reports", "fn": _da_arbitration, "default_range": "current_month",
        "kw": ["arbitration", "risk reports", "arbitration reports"],
        "def": "scan_abritrations rows, billed $3 per report."},
    "scans_by_location": {"label": "Scans by location", "fn": _da_scans_by_location, "default_range": "current_month",
        "kw": ["scans by location", "location scan", "by location", "location volume"],
        "def": "Total scans grouped by location."},
    "scans_by_user": {"label": "Scans by user (login)", "fn": _da_scans_by_user, "default_range": "current_month",
        "kw": ["scans per user", "scans by user", "per user", "per login", "by login", "by user",
               "which users", "top users", "user scan", "inspector", "scans per inspector"],
        "def": "Scans grouped by user login (scans.user_id → users.email). SDK scans excluded."},
    "projected_revenue": {"label": "Projected revenue this month", "fn": _da_projected_revenue, "default_range": "current_month",
        "kw": ["projected revenue", "revenue for this month", "revenue projection", "expected revenue"],
        "def": "MTD revenue projected to month end (MTD / days elapsed × days in month)."},
    "revenue_breakdown": {"label": "Revenue breakdown", "fn": _da_revenue_breakdown, "default_range": "current_month",
        "kw": ["revenue breakdown", "recurring revenue", "metered revenue", "scan revenue", "revenue streams", "revenue by type"],
        "def": "Recurring + metered + code-clear + arbitration revenue for the month."},
    "declining_customers": {"label": "Customers with declining volume", "fn": _da_declining_customers, "default_range": "current_month",
        "kw": ["declining", "decline", "dropping", "losing volume", "down customers"],
        "def": "Customers whose MTD scans are below the same window last month."},
    "cold_scans": {"label": "Cold scans (coming soon)", "fn": _da_cold_scans, "default_range": "current_month",
        "kw": ["cold scan", "cold scans"],
        "def": "Cold scan tracking — coming soon."},
    "adapter_revenue": {"label": "Adapter revenue (pending)", "fn": _da_adapter_revenue, "default_range": "current_month",
        "kw": ["adapter", "adapters sold", "adapter revenue"],
        "def": "Adapter (sold) revenue — pending data source."},
}

DA_SUGGESTIONS = [
    "How many scans were completed today?",
    "Show scans this month versus last month.",
    "Show top 15 customers by scan count.",
    "Which demo accounts had the most scans?",
    "Show billable scans by customer.",
    "Show code clears by customer.",
    "Show arbitration reports generated this month.",
    "How many scans per user (login)?",
    "Show cold scans by location.",
    "What is projected revenue for this month?",
    "Show customers with declining scan volume.",
]


def _da_easter_egg(question):
    q = (question or "").lower()
    if "who" in q and "parry" in q:
        return "He is the CarDr of course 🚗"
    if "who" in q and "linda" in q:
        return "She is the Queen ;-)"
    if "who" in q and "greg" in q:
        return "Greg is the Master of the Motor Market, obviously !"
    return None


def _da_keyword_match(question):
    q = question.lower()
    # Unique-token intents win deterministically (avoids substring tie collisions,
    # e.g. "cold scans by location" must route to cold_scans, not scans_by_location).
    if "cold scan" in q:
        return "cold_scans"
    if "adapter" in q:
        return "adapter_revenue"
    best, score = None, 0
    for key, cfg in DA_INTENTS.items():
        sc = sum(1 for kw in cfg["kw"] if kw in q)
        if sc > score:
            best, score = key, sc
    return best if score > 0 else None


DA_STOP = {
    "the", "inc", "llc", "auto", "group", "corporate", "account", "company", "co",
    "auctions", "auction", "motors", "automotive", "of", "and", "manheim",
    "scans", "scan", "show", "code", "clears", "clear", "report", "reports", "revenue",
    "sales", "this", "month", "today", "customer", "customers", "location", "locations",
    "user", "users", "login", "many", "how", "per", "for", "data", "test", "demo",
}


def _da_match_filter(question):
    """Detect a specific location or customer named in the question.
    Full-name substring match wins (longest); falls back to a distinctive token
    (e.g. 'IAA') for short acronyms."""
    q = (question or "").lower()
    qwords = set(re.findall(r"[a-z0-9]+", q))
    locs = fetch_all("SELECT id, COALESCE(NULLIF(dba_name,''), legal_name) name, account_id FROM locations")
    accs = fetch_all("SELECT id, COALESCE(NULLIF(dba_name,''), legal_name) name FROM accounts")

    best, blen = None, 0
    for r in locs:
        nm = (r["name"] or "").strip()
        low = nm.lower()
        toks = [w for w in re.findall(r"[a-z0-9]+", low) if len(w) >= 3]
        full = len(low) >= 6 and low in q
        tok_and = len(toks) >= 2 and all(w in qwords for w in toks)
        if (full or tok_and) and len(low) > blen:
            best = {"loc_id": r["id"], "loc_name": nm, "acc_id": r["account_id"]}
            blen = len(low)
    for r in accs:
        nm = (r["name"] or "").strip().lower()
        if len(nm) >= 6 and nm in q and len(nm) > blen:
            best = {"acc_id": r["id"], "acc_name": (r["name"] or "").strip()}
            blen = len(nm)
    if best:
        return best

    # Token fallback (accounts) for short acronyms like "IAA".
    for r in accs:
        nm = (r["name"] or "").strip()
        toks = [w for w in re.findall(r"[a-z0-9]+", nm.lower()) if len(w) >= 3 and w not in DA_STOP]
        if any(tk in qwords for tk in toks) and len(nm) > blen:
            best = {"acc_id": r["id"], "acc_name": nm}
            blen = len(nm)
    return best


DA_PERIOD_PHRASES = [
    ("last month", "last_month"), ("previous month", "last_month"),
    ("this month", "current_month"), ("current month", "current_month"),
    ("last quarter", "last_quarter"), ("previous quarter", "last_quarter"),
    ("this quarter", "this_quarter"), ("current quarter", "this_quarter"),
    ("last week", "last_week"), ("previous week", "last_week"), ("this week", "this_week"),
    ("last year", "last_year"), ("previous year", "last_year"),
    ("this year", "this_year"), ("year to date", "this_year"), ("ytd", "this_year"),
    ("yesterday", "yesterday"), ("today", "today"),
]
DA_PERIOD_LABEL = {
    "today": "Today", "yesterday": "Yesterday", "this_week": "This Week", "last_week": "Last Week",
    "current_month": "This Month", "last_month": "Last Month", "this_quarter": "This Quarter",
    "last_quarter": "Last Quarter", "this_year": "This Year", "last_year": "Last Year",
}


def _da_detect_period(text):
    t = (text or "").lower()
    for phrase, key in DA_PERIOD_PHRASES:
        if phrase in t:
            return key
    return None


def _da_detect_metric(text):
    t = (text or "").lower()
    if "arbitration" in t or "risk report" in t:
        return "arbitration", "Arbitration Reports"
    if "code clear" in t or "codes cleared" in t or "clears" in t:
        return "code_clears", "Code Clears"
    if "billable" in t:
        return "billable", "Billable Scans"
    return "scans", "Scans"


def _da_metric_value(metric, start, end, flt):
    f, t = date_bounds(start, end)
    cl, cp, _ = _da_filter_clause(flt)
    if metric == "code_clears":
        sql = f"SELECT COUNT(*) c FROM scans s WHERE s.is_deleted=0 AND s.code_cleared=1 AND s.created>=%s AND s.created<%s{cl}"
    elif metric == "arbitration":
        sql = f"""SELECT COUNT(*) c FROM scan_abritrations ar JOIN scans s ON ar.scan_id=s.id
                  WHERE ar.is_deleted=0 AND s.is_deleted=0 AND s.created>=%s AND s.created<%s{cl}"""
    elif metric == "billable":
        sql = f"""SELECT COUNT(*) c FROM scans s LEFT JOIN accounts a ON s.account_id=a.id
                  WHERE {NOT_DEMO} AND (s.partner_id IS NULL OR s.partner_id<>{INTERNAL_TEST_PARTNER_ID})
                    AND (a.is_demo_account=0 OR a.is_demo_account IS NULL)
                    AND s.created>=%s AND s.created<%s{cl}"""
    else:
        sql = f"SELECT COUNT(*) c FROM scans s WHERE {TOTAL_FILTER} AND s.created>=%s AND s.created<%s{cl}"
    return int(fetch_one(sql, [f, t] + cp)["c"])


def _da_compare(question, date_range):
    """Two-entity / two-period comparison. Returns a result dict or None."""
    q = question or ""
    parts = [p.strip() for p in re.split(r"\bvs\.?\b|\bversus\b|\bcompared to\b|\bcompare\b", q, flags=re.I) if p.strip()]
    metric, mlabel = _da_detect_metric(q)
    left, right = (parts[0], parts[1]) if len(parts) >= 2 else (q, "")
    lp, rp = _da_detect_period(left), _da_detect_period(right)
    lf, rf = _da_match_filter(left), _da_match_filter(right)
    ename = lambda flt: (flt.get("loc_name") or flt.get("acc_name")) if flt else None

    # Case A — period vs period (optionally for one entity)
    if lp and rp and lp != rp:
        flt = _da_match_filter(q)
        ls, le, _ = _da_range(lp)
        rs, re_, _ = _da_range(rp)
        lv = _da_metric_value(metric, ls, le, flt)
        rv = _da_metric_value(metric, rs, re_, flt)
        Ll, Rl = DA_PERIOD_LABEL.get(lp, lp), DA_PERIOD_LABEL.get(rp, rp)
        scope = f" for {ename(flt)}" if flt else ""
        pct = None if rv == 0 else round((lv - rv) / rv * 100, 1)
        ans = f"{mlabel}{scope}: {Ll} {lv:,} vs {Rl} {rv:,}" + (f" ({'+' if pct>=0 else ''}{pct}%)." if pct is not None else ".")
        return {"answer_base": ans, "metrics": {Ll: lv, Rl: rv, "change_pct": pct},
                "table": [{"Period": Rl, mlabel: rv}, {"Period": Ll, mlabel: lv}],
                "chart": {"type": "bar", "x_key": "Period", "y_key": mlabel, "title": f"{mlabel}: {Ll} vs {Rl}"},
                "assumptions": [f"{mlabel} compared across two periods (ET)." + (f" Filtered to {ename(flt)}." if flt else "")],
                "label": "Comparison", "def": f"{mlabel} compared across two periods.",
                "start": ls, "end": le, "range_label": f"{Ll} vs {Rl}"}

    # Case B — entity vs entity (same period)
    if lf and rf and lf != rf:
        pk = _da_detect_period(q) or date_range or "current_month"
        s, e, plabel = _da_range(pk)
        lv = _da_metric_value(metric, s, e, lf)
        rv = _da_metric_value(metric, s, e, rf)
        Ln, Rn = ename(lf), ename(rf)
        per = DA_PERIOD_LABEL.get(pk, plabel)
        pct = None if rv == 0 else round((lv - rv) / rv * 100, 1)
        ans = f"{mlabel} ({per}): {Ln} {lv:,} vs {Rn} {rv:,}" + (f" ({'+' if pct>=0 else ''}{pct}%)." if pct is not None else ".")
        return {"answer_base": ans, "metrics": {Ln: lv, Rn: rv, "change_pct": pct},
                "table": [{"Entity": Ln, mlabel: lv}, {"Entity": Rn, mlabel: rv}],
                "chart": {"type": "bar", "x_key": "Entity", "y_key": mlabel, "title": f"{mlabel}: {Ln} vs {Rn}"},
                "assumptions": [f"{mlabel} for {Ln} vs {Rn} over {per} (ET)."],
                "label": "Comparison", "def": f"{mlabel} compared across two entities.",
                "start": s, "end": e, "range_label": per}

    return None


async def _da_llm_classify(question):
    if not EMERGENT_LLM_KEY:
        return None
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage
        opts = "\n".join(f"- {k}: {v['label']}" for k, v in DA_INTENTS.items())
        sys = ("You route a CarDr internal-analytics question to ONE approved intent key. "
               "Reply with ONLY compact JSON: {\"intent\": \"<key or out_of_scope>\", \"date_range\": \"today|this_week|current_month|last_month|this_quarter|this_year\"}. "
               "If the question is not about CarDr scan/customer/revenue analytics, use out_of_scope.\nIntents:\n" + opts)
        chat = LlmChat(api_key=EMERGENT_LLM_KEY, session_id="da-classify", system_message=sys).with_model("openai", "gpt-5.4")
        resp = await chat.send_message(UserMessage(text=question))
        txt = resp.strip()
        if "```" in txt:
            txt = txt.split("```")[1].replace("json", "", 1).strip()
        data = json.loads(txt)
        intent = data.get("intent")
        if intent == "out_of_scope" or intent in DA_INTENTS:
            return {"intent": intent, "date_range": data.get("date_range")}
    except Exception as ex:
        logging.getLogger(__name__).warning("DA classify failed: %s", ex)
    return None


async def _da_llm_summarize(question, label, base, metrics, table):
    if not EMERGENT_LLM_KEY:
        return base
    try:
        from emergentintegrations.llm.chat import LlmChat, UserMessage
        ctx = {"question": question, "metric_area": label, "computed_metrics": metrics, "sample_rows": (table or [])[:8]}
        sys = ("You are CarDr's data analyst. Given pre-computed, trusted numbers, write a concise 1-2 sentence "
               "executive answer. Use ONLY the numbers provided — never invent figures. No markdown, no preamble.")
        chat = LlmChat(api_key=EMERGENT_LLM_KEY, session_id="da-summary", system_message=sys).with_model("openai", "gpt-5.4")
        resp = await chat.send_message(UserMessage(text=json.dumps(ctx, default=str)))
        out = (resp or "").strip()
        return out or base
    except Exception as ex:
        logging.getLogger(__name__).warning("DA summarize failed: %s", ex)
        return base


@api_router.get("/data-assistant/suggestions")
async def data_assistant_suggestions(_=Depends(get_current_user)):
    return {"suggestions": DA_SUGGESTIONS}


@api_router.get("/data-assistant/recent")
async def data_assistant_recent(user=Depends(get_current_user)):
    seen, out = set(), []
    cursor = db.assistant_logs.find({"user": user["email"]}).sort("timestamp", -1).limit(60)
    async for d in cursor:
        q = (d.get("question") or "").strip()
        key = q.lower()
        if not q or key in seen:
            continue
        seen.add(key)
        out.append({"question": q, "intent": d.get("intent"), "timestamp": d.get("timestamp")})
        if len(out) >= 8:
            break
    return {"recent": out}


async def _da_prepare(question, date_range):
    """Shared: classify question → run approved template. Returns prep dict."""
    egg = _da_easter_egg(question)
    if egg:
        return {"out_of_scope": False, "intent": "fun",
                "cfg": {"label": "Just for fun ✨", "def": "", "fn": None},
                "result": {"answer_base": egg, "fixed": True, "metrics": {}, "table": [],
                           "chart": None, "assumptions": []},
                "start": None, "end": None, "range_label": None}
    if re.search(r"\b(vs\.?|versus|compared to|compare)\b", question, flags=re.I):
        cmp = await run_in_threadpool(_da_compare, question, date_range)
        if cmp:
            return {"out_of_scope": False, "intent": "compare",
                    "cfg": {"label": cmp["label"], "def": cmp["def"], "fn": None},
                    "result": cmp, "start": cmp["start"], "end": cmp["end"],
                    "range_label": cmp["range_label"]}
    intent = _da_keyword_match(question)
    chosen_range = date_range
    if intent is None:
        cls = await _da_llm_classify(question)
        if cls and cls.get("intent") == "out_of_scope":
            return {"out_of_scope": True}
        if cls and cls.get("intent") in DA_INTENTS:
            intent = cls["intent"]
            chosen_range = chosen_range or cls.get("date_range")
    if intent is None or intent not in DA_INTENTS:
        return {"out_of_scope": True}
    cfg = DA_INTENTS[intent]
    rng = chosen_range or cfg["default_range"]
    start, end, range_label = _da_range(rng)
    flt = await run_in_threadpool(_da_match_filter, question)
    result = await run_in_threadpool(cfg["fn"], start, end, flt)
    if result.get("force_range"):
        start, end, range_label = _da_range(result["force_range"])
    return {"out_of_scope": False, "intent": intent, "cfg": cfg, "result": result,
            "start": start, "end": end, "range_label": range_label}


@api_router.post("/data-assistant/query")
async def data_assistant_query(body: AssistantQuery, user=Depends(get_current_user)):
    question = (body.question or "").strip()
    ts = datetime.now(timezone.utc)
    if not question:
        raise HTTPException(status_code=400, detail="Question is required.")

    prep = await _da_prepare(question, body.date_range)
    if prep["out_of_scope"]:
        await db.assistant_logs.insert_one({
            "user": user["email"], "question": question, "intent": "out_of_scope",
            "date_range": None, "result_size": 0, "source": "scope_guard", "timestamp": ts.isoformat()})
        return {"answer": DA_OUT_OF_SCOPE, "metrics": {}, "table": [], "chart": None,
                "date_range": None, "assumptions": [], "definition": "", "intent": "out_of_scope",
                "out_of_scope": True, "timestamp": ts.isoformat()}

    cfg, result, intent = prep["cfg"], prep["result"], prep["intent"]
    start, end, range_label = prep["start"], prep["end"], prep["range_label"]
    if result.get("fixed"):
        answer = result["answer_base"]
    else:
        answer = await _da_llm_summarize(question, cfg["label"], result["answer_base"], result.get("metrics"), result.get("table"))

    await db.assistant_logs.insert_one({
        "user": user["email"], "question": question, "intent": intent,
        "date_range": {"start": start, "end": end, "label": range_label},
        "result_size": len(result.get("table") or []), "source": f"template:{intent}",
        "timestamp": ts.isoformat()})

    return {
        "answer": answer,
        "metrics": result.get("metrics", {}),
        "table": result.get("table", []),
        "chart": result.get("chart"),
        "date_range": {"start": start, "end": end, "label": range_label},
        "assumptions": result.get("assumptions", []),
        "definition": cfg["def"],
        "intent": intent,
        "label": cfg["label"],
        "coming_soon": result.get("coming_soon", False),
        "out_of_scope": False,
        "timestamp": ts.isoformat(),
    }


def _sse(event, data):
    return f"event: {event}\ndata: {json.dumps(data, default=str)}\n\n"


@api_router.post("/data-assistant/stream")
async def data_assistant_stream(body: AssistantQuery, user=Depends(get_current_user)):
    question = (body.question or "").strip()
    ts = datetime.now(timezone.utc)
    if not question:
        raise HTTPException(status_code=400, detail="Question is required.")
    prep = await _da_prepare(question, body.date_range)

    async def gen():
        if prep["out_of_scope"]:
            yield _sse("meta", {"intent": "out_of_scope", "out_of_scope": True, "metrics": {},
                                "table": [], "chart": None, "date_range": None, "assumptions": [],
                                "definition": "", "timestamp": ts.isoformat()})
            for w in DA_OUT_OF_SCOPE.split(" "):
                yield _sse("delta", {"t": w + " "})
            await db.assistant_logs.insert_one({
                "user": user["email"], "question": question, "intent": "out_of_scope",
                "date_range": None, "result_size": 0, "source": "scope_guard", "timestamp": ts.isoformat()})
            yield _sse("done", {"answer": DA_OUT_OF_SCOPE})
            return

        cfg, result, intent = prep["cfg"], prep["result"], prep["intent"]
        start, end, range_label = prep["start"], prep["end"], prep["range_label"]
        yield _sse("meta", {
            "intent": intent, "label": cfg["label"], "out_of_scope": False,
            "coming_soon": result.get("coming_soon", False),
            "metrics": result.get("metrics", {}), "table": result.get("table", []),
            "chart": result.get("chart"),
            "date_range": {"start": start, "end": end, "label": range_label},
            "assumptions": result.get("assumptions", []), "definition": cfg["def"],
            "timestamp": ts.isoformat()})

        base = result["answer_base"]
        streamed = ""
        if EMERGENT_LLM_KEY and not result.get("coming_soon") and not result.get("fixed"):
            try:
                from emergentintegrations.llm.chat import LlmChat, UserMessage, TextDelta, StreamDone
                ctx = {"question": question, "metric_area": cfg["label"],
                       "computed_metrics": result.get("metrics"), "sample_rows": (result.get("table") or [])[:8]}
                sys = ("You are Parry, CarDr's friendly data analyst. Given pre-computed, trusted numbers, "
                       "write a concise 1-2 sentence answer. Use ONLY the numbers provided — never invent "
                       "figures. No markdown, no preamble.")
                chat = LlmChat(api_key=EMERGENT_LLM_KEY, session_id="da-stream", system_message=sys).with_model("openai", "gpt-5.4")
                async for chunk in chat.stream_message(UserMessage(text=json.dumps(ctx, default=str))):
                    if isinstance(chunk, TextDelta) and chunk.content:
                        streamed += chunk.content
                        yield _sse("delta", {"t": chunk.content})
                    elif isinstance(chunk, StreamDone):
                        break
            except Exception as ex:
                logging.getLogger(__name__).warning("DA stream failed: %s", ex)

        if not streamed.strip():
            for w in base.split(" "):
                streamed += w + " "
                yield _sse("delta", {"t": w + " "})
            streamed = base

        await db.assistant_logs.insert_one({
            "user": user["email"], "question": question, "intent": intent,
            "date_range": {"start": start, "end": end, "label": range_label},
            "result_size": len(result.get("table") or []), "source": f"template:{intent}:stream",
            "timestamp": ts.isoformat()})
        yield _sse("done", {"answer": streamed.strip()})

    return StreamingResponse(gen(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


def _build_manheim_report(from_date, to_date):
    """Build an .xlsx of Manheim (partner 10) scans for a date range. Returns (filename, bytes)."""
    import openpyxl
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter
    et_today = datetime.now(BIZ_TZ).strftime("%Y-%m-%d")
    fd = from_date or "2026-04-01"
    td = to_date or et_today
    start_u, end_u = date_bounds(fd, td)
    rows = fetch_all(
        f"""SELECT s.created, {DA_LOC} loc,
                   s.vin_number, s.year, s.make, s.model, s.odometer
            FROM scans s LEFT JOIN locations l ON s.location_id=l.id
            WHERE s.partner_id=%s AND s.is_deleted=0 AND s.created>=%s AND s.created<%s
            ORDER BY s.created ASC""",
        [MANHEIM_PARTNER_ID, start_u, end_u])
    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = "Manheim Scans"
    ws.append(["Date", "Location Name", "VIN", "Year", "Make", "Model", "Mileage"])
    for r in rows:
        c = r["created"]
        d = c.replace(tzinfo=timezone.utc).astimezone(BIZ_TZ).strftime("%Y-%m-%d") if c else ""
        ws.append([d, (r["loc"] or "").strip(), r["vin_number"] or "", r["year"] or "",
                   r["make"] or "", r["model"] or "", r["odometer"] if r["odometer"] is not None else ""])
    for cell in ws[1]:
        cell.font = Font(bold=True)
    for i, w in enumerate([12, 32, 20, 8, 16, 22, 12], 1):
        ws.column_dimensions[get_column_letter(i)].width = w
    ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return f"manheim_scan_summary_{fd}_to_{td}.xlsx", buf.getvalue()


@api_router.get("/reports/manheim-scan-summary")
async def manheim_scan_report(from_date: str = Query(None), to_date: str = Query(None), _=Depends(get_current_user)):
    fname, content = await run_in_threadpool(_build_manheim_report, from_date, to_date)
    return StreamingResponse(
        io.BytesIO(content),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{fname}"'})


# --- Modular routers: extracted feature-specific route groups ---
from routers import reseller as reseller_router  # noqa: E402 — must be after api_router setup
from routers import collections as collections_router  # noqa: E402
from routers import inventory as inventory_router  # noqa: E402
from routers import adapters as adapters_router  # noqa: E402
reseller_router.init(api_router)
collections_router.init(api_router)
inventory_router.init(api_router)
adapters_router.init(api_router)

app.include_router(api_router)

app.add_middleware(
    CORSMiddleware,
    allow_origins=os.environ.get('CORS_ORIGINS', '*').split(','),
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
)

logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(name)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)


@app.on_event("startup")
async def seed_admin():
    await db.users.create_index("email", unique=True)
    email = os.environ["ADMIN_EMAIL"].strip().lower()
    password = os.environ["ADMIN_PASSWORD"]
    existing = await db.users.find_one({"email": email})
    if existing is None:
        await db.users.insert_one({
            "email": email,
            "password_hash": hash_password(password),
            "name": "Admin",
            "role": "admin",
            "created_at": datetime.now(timezone.utc).isoformat(),
        })
        logger.info("Seeded admin user %s", email)
    elif not verify_password(password, existing["password_hash"]):
        await db.users.update_one({"email": email}, {"$set": {"password_hash": hash_password(password)}})
        logger.info("Updated admin password for %s", email)


@app.on_event("startup")
async def seed_dealerlink_defaults():
    """DealersLink reseller billing defaults (commission tiers + OXMOOR special account).
    Implementation lives in `routers/reseller.py` — see `_build_dealerlink_report` and
    friends there for the full billing engine."""
    from routers.reseller import seed_dealerlink_defaults as _seed
    await _seed()


@app.on_event("startup")
async def seed_location_sub_overrides():
    """Seed known MongoDB-backed location subscription overrides.

    America's Auto Auction-Greer (location 659, partner 12) is not present in the
    MySQL `subscriptions` table but should be billed under the same "200 MIN PER MO
    2.00 A SCAN" plan (plan_id 41) as Atlanta GA (location 661), from 2026-07-01
    onwards. Idempotent — safe to run on every startup."""
    await db.location_subs_override.update_one(
        {"location_id": 659, "plan_id": 41},
        {"$setOnInsert": {
            "location_id": 659,
            "partner_id": 12,
            "plan_id": 41,
            "plan_name": "200 MIN PER MO 2.00 A SCAN",
            "subscription_price": 200.0,
            "start_date": "2026-07-01",
            "end_date": None,
            "status": "active",
            "note": "America's Auto Auction-Greer — billing added via override "
                    "(MySQL subscriptions table has no row for this location).",
            "created_at": datetime.now(timezone.utc).isoformat(),
        }},
        upsert=True,
    )
    _invalidate_loc_sub_overrides_cache()


@app.on_event("shutdown")
async def shutdown_db_client():
    mongo_client.close()
