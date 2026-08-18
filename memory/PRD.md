# CarDr Scan Intelligence Dashboard

> 2026-06 (latest session): Deployment-readiness fixes applied — added .limit() to all unbounded Mongo queries in server.py (lines ~1251/1252/1256/1570/1646/1958); removed .env / *.env / memory/test_credentials.md entries from .gitignore (required by Emergent deploys). MySQL-external-DB finding from deployment checker is an ACCEPTED WARN by design (RDS via SOCKS5, already live at hq.cardr.com). Codebase is ready for the user to redeploy the "show all adapter sales" listing. — PRD

## Original Problem Statement
Build a dashboard that mimics the CarDr Lovable reference app, connected to a live MySQL RDS database (`prod_obdiq_db` on AWS RDS, read-only user `cardr_readonly`).

## User Choices (Phase 1)
- Read-only dashboard (no create/edit).
- Simple username/password login: `parry@cardr.com` / `demo123`.
- Build **Dashboard (Scan Intelligence) ONLY** first.
- Goals: scans by location, top scan location, scan details on request, graph of scans by partner (volume), default to **today** with date / date-range selector.
- No Download/export yet.
- Mimic the CarDr dark-slate design (gradient stat cards, CarDr logo).

## Architecture
- **Frontend**: React 19 + Tailwind, recharts, sonner, lucide-react. JWT stored in localStorage (`cardr_token`), Bearer auth.
- **Backend**: FastAPI. Auth users in MongoDB (admin seeded on startup, bcrypt). Read-only data queried from MySQL RDS via `pymysql` with a `DBUtils.PooledDB` connection pool (12 conns, ping=1) + 1 retry on OperationalError.
- **DB**: MySQL `prod_obdiq_db` — key tables: `scans` (~139k), `locations`, `partners`, `accounts`, `users`.

## Implemented (2026-06-25)
- JWT login + protected routes (`/api/auth/login`, `/api/auth/me`).
- Dashboard endpoints: `/api/dashboard/stats`, `/scans-by-partner`, `/scans-by-location`, `/daily-trend`, `/monthly-trend`, `/scans` (paginated, search + dimension filters), `/api/filters`.
- Count correctness: US-Eastern day boundaries (CONVERT_TZ), demo scans excluded for APP metrics; `created` is UTC.
- **Total Scans = APP + SDK.** APP = `partner_sdk_id` null/0 (non-demo). SDK = `partner_sdk_id` not null/non-zero (demo NOT excluded, since SDK scans are demo-flagged). SCANS TOTAL definition retired in favor of SCANS THIS MONTH.
- Executive redesign: bold headline total in page header (APP/SDK small); TOTAL SCANS hero card with APP/SDK doughnut; SCANS THIS MONTH card with MoM growth + 6-month sparkline; Most Active Locations Top 10 (clickable, no scroll); Daily trend (this month) + Monthly volume (12 mo) charts moved above filters; Partner volume + Location ranking; paginated Scan Details table.
- MySQL connection pooling (DBUtils) + retry; frontend error toasts.
- Verified: backend 27/27 tests (iter 1-3), count-fix verified, SDK formula confirmed via curl (967 app + 103 sdk = 1070), full UI verified via screenshots.

## Metric Definitions (current)
- TOTAL SCANS (header + hero) = APP (period, ET, non-demo) + SDK (period, ET, partner_sdk_id set, demo included).
- DAILY & MONTHLY TRENDS = TOTAL (APP + SDK) volume — daily for current ET month, monthly for last 12 ET months.
- SCANS THIS MONTH = APP scans in current ET calendar month (+ MoM growth + 6-month sparkline).
- MOST ACTIVE LOCATIONS = top 10 (single location view, no scroll, clickable → filters table).
- MODULE filter = scans whose `modules` JSON contains the ECU module (Transmission, Engine, ABS, Airbag, Body, HVAC, Steering, TPMS).
- Scan table report links: scan_report_url + arbitration_report_url (arbitration only when a scan_abritrations row exists), base = env REPORT_BASE_URL (default https://prods.obdiq.com), path uses scans.id PK + access_token. URL PATTERN IS A BEST-GUESS pending confirmation.

## UI (current — modern dark theme)
- Title "CarDr Scan Intelligence Dashboard" (H1 + tab via document.title); new CarDr logo (gradient badge + Diagnostics tagline).
- Fresh agency palette: deep navy bg with radial glows, glass surfaces, vibrant blue/cyan/violet/teal gradients.
- Layout: exec header (bold APP+SDK total) → 3 hero cards (Total Scans+donut, Scans This Month, Top-10 Locations) → Daily+Monthly trends → full-width Partner volume → Filters (incl. Module) → Scan Details table with PDF links.

## Backlog (future phases)
- P1: SDK Dashboard page; Partners / Accounts / Locations / Users list pages.
- P1: CSV/Excel "Download Report" export.
- P2: Plans, Subscriptions, Invoice pages.
- P2: Module filter, arbitration/risk report links, repair-cost column, per-scan detail drill-down.
- P2: Refresh-token rotation, brute-force lockout (currently single-admin only).

## Next Tasks
- Confirm metric definitions with stakeholder vs. legacy CarDr numbers.
- Add the next prioritized page (likely Locations or SDK Dashboard).

- **Two dashboard hero cards** (respect active filters): **Code Cleared** = `scans` where `code_cleared=1`; **Arbitration Risk Reports Generated** = count of `scan_abritrations` (DB table is spelled "abritrations") joined to scans. Added to `/dashboard/stats` (`code_cleared`, `arbitration_reports`).

- **Scan Details** moved to its own tab (`/scans`, `ScanDetails.jsx`) with its own filters + table; main Dashboard now focuses on executive KPIs/charts/MoM (scan table removed).
- **MoM-by-location card fixed**: now MTD vs prior-month **same date range** (was MTD vs full prior month). `mom-by-location` uses elapsed-window logic; labels show "(1–DD)".
- **New MANHEIM tab** (`/manheim`, `Manheim.jsx`), partner-level pull (`scans.partner_id=10`):
  - 2a small hero: Total Scans Today.
  - 2b big: Scans by Location (horizontal bar) for a from/to date range (default today).
  - 2c: Revenue MTD vs prior-MTD by location — grouped bar + change table (rate $1.25/scan).
  - Endpoints: `/dashboard/manheim/overview`, `/dashboard/manheim/mtd-revenue`.
- Sidebar: added SCAN DETAILS + MANHEIM nav items.


- New **REVENUE** sidebar item (CircleDollarSign icon, before Settings) + client routing (`/revenue`). Sidebar refactored to use react-router navigate; DASHBOARD + REVENUE enabled, others still disabled.
- Page `pages/Revenue.jsx` + `components/RevenueCharts.jsx`: 3 KPI cards (Total Revenue/mo, Subscribed Locations, ARPL), Revenue-by-Plan donut, Top-Locations bar, Revenue-by-Partner bar, subscription detail table. Filters: month (default current ET month, last 12), partner, location.
- Backend: `/api/dashboard/revenue` + `/api/dashboard/revenue/options`. Revenue rules:
  - Base = subscriptions `status='active' AND is_active=1 AND is_deleted=0 AND subscription_type='location' AND subscription_price>0`, location `is_demo_location=0`, and billing window `start_date<=monthEnd AND (renew_date IS NULL OR renew_date>=monthStart)`.
  - Price source = `subscriptions.subscription_price`; EXCEPT metered partners billed per scan: partner 10 (Manheim) @ $1.25/scan, partner 9 (RB Global/IAA) @ $1.80/scan.
  - **RB Global (partner 9)** has no subscriptions: its locations are pulled from the `locations` table (partner_id=9, non-demo, active) and metered per scan @ $1.80 (per-location breakdown), PLUS the IAA SDK aggregate line. Location dropdown populated from locations table; partner selectable. Location scans (partner_id=9, location-tagged) and IAA SDK scans (no location) are disjoint — no double counting.
  - **IAA SDK channel:** scans where `scans.partner_sdk_id` ∈ `partner_sdks(partner_name='IAA SDK')` billed @ $1.80/scan (demo NOT excluded), one "IAA SDK (all locations)" line attributed to RB Global.
  - **Excluded everywhere:** partner_id=2 "Internal Testing Acc"; plan_id=27 "Demo Scan Package"; account-type subs; $0 subs.
- Hero KPI cards restyled to gradient executive style (Total Revenue + MoM %up/down badge vs prior month + recurring/metered split bar, Subscribed Locations + top-partners legend, ARPL + top-earning location). MoM computed by running the revenue calc for the previous month (`_build_revenue_items` helper); respects active month/partner/location filters.
- **Revenue Growth line chart** (`/api/dashboard/revenue/trend`): Monthly (12 months of a selectable year) / Yearly (2024→current) toggle, recharts area line, respects partner/location filters. Lean per-month total via `_month_revenue_total()` (4 aggregate queries, validated against detailed endpoint) with immutable past-month caching.
- Verified live: June 2026 = $88,975 / 244 locs / ARPL $364.65; partner & month filters work.
- OPEN: plan_id=29 "Manheim Dallas -" is a flat $10,000/mo (1 sub) — left as subscription_price per spec (only plan 32 was specified for per-scan). Confirm if it should also be metered.

## Implemented (2026-06-29)
- **SOCKS5 proxy support for RDS** — WORKING. DB now connects live via proxy `34.236.163.185:1080` (CarDr whitelisted the proxy IP on RDS). Config in `backend/.env` (`MYSQL_PROXY_*`), `_mysql_creator()` (PySocks + pymysql `defer_connect`). Preview verified live (stats return real data).
- **FIX:** restored `backend/requirements.txt` to the clean 30-line list + `PySocks` (a prior `pip freeze` had bloated it to 129 pkgs incl. a `litellm @ https://…whl` URL pin → caused production Cloudflare 520). Production must be REDEPLOYED with the corrected requirements.
- Added `/api/health/egress-ip`; rebranded floating badge to "CarDr".
- **Top 10 / Bottom 10 MoM Growth Locations** hero tabs (`/api/dashboard/mom-locations`).
  - Compares **this month-to-date (1→today)** vs **same date range last month (1→today)**, ET-based, TOTAL_FILTER (APP+SDK).
  - Excludes inactive locations (`locations.is_active = 1`).
  - Brand-new locations (0 prior, >0 now) flagged "NEW" and rank at top of growth; full declines show -100%.
  - Rows clickable → filter Scan Details table. Component: `frontend/src/components/MomLocationRanking.jsx`.
- Verified live: DB connectivity restored (GCP us-central1 egress whitelisted on RDS), endpoint returns 200 with real data, UI screenshot confirmed.
- OPEN QUESTION: whether brand-new (0-prior) locations should remain in Top-10 growth or be split out so measurable % growth surfaces.

## Implemented (2026-06-30) — Redesign Doc Phase 2: SALES TAB (item 16)
- **New `/sales` page** (`pages/Sales.jsx`) + route in `App.js`; SALES nav already in Sidebar (between Revenue and SDK Dashboard).
- **MongoDB write-ops** (MySQL is read-only): collections `sales_targets` (key=month), `sales_owners` (`_id='owners'`, defaults Doug/Natasha/Greg/Other, admin-addable), `account_meta` (key=account_id → sales_owner, status, target_scans).
- **Backend endpoints** in `server.py`: `GET /api/sales/overview?month=`, `PUT /api/sales/targets?month=`, `GET /api/sales/owners`, `POST /api/sales/owners`, `PUT /api/sales/account-meta/{account_id}`. Code-clear billed $1/clear, arbitration $3/report; scan revenue reuses `_month_revenue_total`.
- **Page sections:** editable Monthly Targets panel (Revenue, Total Scans, Code Clear, Arbitration, Cold Scan — feed Dashboard goal lines + Revenue gap calc); 4 revenue hero cards (Scan / Code Clear / Arbitration / Cold Scan "Coming Soon") with progress-vs-target bars; Demo Account Tracking (auto-listed from MySQL `accounts.is_demo_account=1`, inline-editable owner/status/target-scans, summary stats: scans MTD, demo count, converted, conversion rate); Sales Pipeline (auto-promotes demos with target_scans>0, progress bars).
- Verified: backend 6/6 pytest + curl (writes persist); frontend 100% Playwright (login→nav→edits persist→pipeline promotion→add owner→month switch). Test report: `/app/test_reports/iteration_6.json`.
- NOTE: `server.py` now ~1547 lines — flagged for future split into a sales router module.

## Implemented (2026-06-30) — Redesign Doc Phases 3-5: REVENUE, DASHBOARD, MANHEIM (items 3-15)
- **Revenue tab (items 8-11):** `/dashboard/revenue` now async, returns recurring/usage split (% shares), Projected Month-End, Target (from `sales_targets`) + Gap; `billing_breakdown` (Subscription/Usage Only/Minimum+Usage tiles); Direct vs Indirect (DealersLink partner_id=3 = Indirect); per-row Sales Owner column (editable, persists via `owner_assignments` keyed `loc:{id}`).
- **Dashboard tab (items 3-7):** global period selector (Today/Week/Month/Quarter/Custom, default **This Month**); new `/dashboard/period-comparison` (current vs prior daily lines + green target line + Best Day/Daily Avg/Projected/Achievement); "Scans This Month" card uses a month-to-date comparison (selector-independent) while the Daily Scan Trend chart follows the selector; Code Clear/Arbitration cards show revenue sub-labels ($1/clear, $3/report); Most Active Locations show per-location MoM delta / NEW badge (`stats.most_active_locations[].mom_pct`).
- **Manheim tab (items 12-15):** contract summary bar (1 MSA, N active locations, $1.25/scan usage-based, editable Sales Owner via `owner_assignments` entity `partner:10`); MTD Revenue hero card with MoM %; Revenue-by-Location table TOTAL row + "% of Total" column. $2.5M plan value never shown.
- **Generic owner-assignment endpoints:** `GET /api/sales/owner-assignments`, `PUT /api/sales/owner-assignment` (entity→sales_owner), reused by Revenue rows and Manheim.
- **Design system (items 2,17):** APP=#0A84FF, SDK=#00C896, current=solid blue, prior=gray dashed, target=green line.
- Verified: backend 11/11 pytest (iteration_7) + curl; Revenue 4/4 & Manheim 4/4 frontend; Dashboard items 3-7 confirmed via screenshot after fixing the default-period (was "Today" with no data → now "This Month"). `server.py` ~1750 lines — split into routers is a backlog item.

## Implemented (2026-06-30) — "Ask CarDr Data" NL Data Assistant (new tab)
- **New `/ask` page** (`pages/AskData.jsx`), bold "ASK CARDR DATA" sidebar item (Sparkles icon) after SALES; route in `App.js`.
- **Secure controlled query-template engine** in `server.py`: `POST /api/data-assistant/query`, `GET /api/data-assistant/suggestions`. 13 approved intents (`DA_INTENTS`): total scans, month-vs-last, top customers, top demo accounts, billable by customer, code clears, arbitration, scans by location, projected revenue, revenue breakdown, declining customers, cold scans (coming soon), adapter revenue (pending source). All queries are fixed parameterized SELECTs — user/LLM text NEVER becomes SQL.
- **AI (Emergent universal key, gpt-5.4 via emergentintegrations):** used ONLY to (1) classify free-text questions into an approved intent (or out_of_scope) and (2) write the prose summary from pre-computed trusted numbers. Keyword router runs first; LLM is the fallback classifier. Unique-token short-circuit ('cold scan'→cold_scans, 'adapter'→adapter_revenue) for deterministic routing.
- **Security:** read-only, approved tables only, MongoDB `assistant_logs` query logging (user, question, intent, date_range, result_size, source, timestamp), result-size limits (LIMIT 50), MySQL read_timeout (20s), and exact out-of-scope rejection string. SQL-injection attempts are rejected (templates are fixed).
- **UI:** question box + range selector, suggested chips, AI answer card + metric tiles, optional bar chart, results table with Export CSV, timestamp + date range, data-source/definition + assumptions notes.
- Verified: testing agent iteration_8 — backend 23/23 after fixing the cold-scans keyword collision; frontend 100% (chips, free-text, OOS guard, SQL-injection rejection, range override, CSV, logging). LLM calls are LIVE (not mocked).
- Metric gaps flagged to user: **Adapter revenue** (user says "adapters sold are in system" but no adapter table found in schema — needs source) and **Cold scans** (user confirmed "coming soon") — both return graceful "pending/coming soon" answers.
- `server.py` now ~2200 lines — router split is a P1 backlog item.

## Tweaks (2026-06-30 PM)
- Renamed assistant tab "Ask CarDr Data" → **"Ask Parry's AI"** (sidebar + page H1); removed "secure read-only" subtitle and "Read-only · approved queries" badge for a friendlier feel; larger input font; brighter/bolder answer text + cyan metric tiles.
- **Dashboard "Scans This Month"** card now counts **APP+SDK** (was APP-only) so it's consistent with the Total Scans card. Backend `scans_month` switched from APP_ONLY+NOT_DEMO to TOTAL_FILTER.

## Streaming (2026-06-30) — Ask Parry's AI live responses
- New SSE endpoint `POST /api/data-assistant/stream` (text/event-stream): emits a `meta` event (intent/metrics/table/chart/date_range/definition) immediately, then word-by-word `delta` events from the LLM (`chat.stream_message`, gpt-5.4, TextDelta only), then a `done` event. Falls back to streaming the template base answer if no LLM/coming-soon. Shared `_da_prepare` helper refactored out of `/query`.
- Frontend `AskData.jsx` consumes the stream via `fetch` + ReadableStream reader (axios can't stream); answer types out live with a blinking cyan cursor; chart/table/metrics appear instantly from the meta event. Verified via curl SSE + screenshot.

## Manheim Excel report (2026-06-30)
- Backend `GET /api/reports/manheim-scan-summary?from_date&to_date` (auth) streams an .xlsx (openpyxl) of partner 10 scans: Date (ET), Location Name, VIN, Year, Make, Model, Mileage (odometer). Bold/frozen header, sorted by created. `_build_manheim_report` runs in threadpool; openpyxl imported lazily; added `openpyxl>=3.1.0` to requirements.txt.
- Manheim tab has a green **"Download Excel"** button (data-testid=manheim-download-excel) that downloads the report for the currently selected From/To range (axios blob). Verified for 1-day and Apr1→today (48k rows).
- A one-off static copy was also generated at `/app/frontend/public/reports/manheim_scan_summary_apr1_to_today.xlsx`.

## Ask Parry's AI improvements (2026-06-30)
- Added **`scans_by_user`** intent — "scans per user/login" groups scans by `scans.user_id → users.email` (login), SDK scans excluded. Columns: User · Login · Scans.
- **Arbitration** now groups by **location** with a **Customer** column (was account-only), and supports a named-entity filter.
- New **`_da_match_filter`** detects a specific location or customer named in the question (longest-match wins) and passes a `flt` to handlers; arbitration & scans_by_user honor it (e.g. "arbitration reports by Manheim New York" → location-filtered, shows Location + Customer). All handlers now accept `flt=None`.

## Ask Parry's AI — name-filter extended to most intents (2026-06-30)
- `_da_match_filter` upgraded: locations match by full-name substring OR token-AND (all significant words present, so "Manheim Atlanta" matches "Manheim Atlanta, GA"); accounts match full name OR a distinctive token (so "IAA" → "IAA Inc"), with a `DA_STOP` stopword guard (excludes generic words + "manheim" to avoid over-broad account hijack).
- `flt` now applied in: total_scans, month_vs_last, top_customers, billable_by_customer, code_clears (now grouped by location+customer), scans_by_location, arbitration, scans_by_user. So questions like "code clears at Manheim Atlanta", "scans for IAA", "total scans for Manheim Atlanta this month" answer down to the specific site/customer. Verified via API.

## Ask Parry's AI — two-entity / two-period comparisons (2026-06-30)
- New `_da_compare` engine triggered by "vs / versus / compared to / compare". Handles **entity-vs-entity** (e.g. "code clears for Manheim New York vs Manheim Atlanta") and **period-vs-period** (e.g. "scans for IAA this month vs last month", "scans this month vs last month"). Metric auto-detected (scans / code clears / arbitration / billable) via `_da_detect_metric`; periods via `_da_detect_period`; entities via `_da_match_filter`.
- `_da_range` extended with `last_week`, `last_quarter`, `last_year`. `_da_metric_value` computes a single count for any (metric, range, entity-filter). Comparison returns a 2-row table + 2-bar chart + change %; LLM summarizes. Wired into `_da_prepare` before normal routing. Verified via API + screenshot (renders as a "COMPARISON" card).

## Code-review cleanup (2026-06-30)
- **Security:** removed hardcoded secrets from all `backend/tests/*.py`. New `tests/conftest.py` calls `load_dotenv(backend/.env)` so tests read `ADMIN_EMAIL`, `ADMIN_PASSWORD`, and `MYSQL_HOST/PORT/USER/PASSWORD/DB` from env (incl. the prod RDS readonly creds previously hardcoded in test_new_features.py / test_iter4_features.py). `conftest.mysql_cfg()` builds the direct-MySQL config from env. `.env` is already gitignored.
- Removed unused `Request` import from `server.py`.
- **False positives (no change):** the review's `is`-vs-`==` "anti-patterns" are all correct `is None`/`is not None`; pyflakes found no undefined variables.
- **Deliberately deferred (backlog, not bugs):** high-complexity refactors of `_build_revenue_items`, `_month_revenue_total`, `scans_detail`, `_revenue_payload`, `dashboard_stats`, `_period_comparison_mysql` — skipped intentionally because the app is in production and these touch billing logic (high regression risk). Tracked alongside the `server.py` → routers split.
- Verified: testing agent iteration_9 — 16/16 backend regression + 100% frontend smoke, no regressions; security audit confirms zero secret literals remain in tests.


## Adapter (Hardware) Inventory in Revenue tab (2026-06 — this session)
- **New feature:** track one-time adapter/hardware sales that roll into Revenue totals. Stored in MongoDB collection `adapter_inventory` (MySQL stays read-only).
- **User decisions:** (1) each sale counts toward a user-picked month; (2) tagged to EITHER a location OR an account; (3) adapter revenue is added into Total Revenue + shown as its own "Hardware / Adapters" tile in the Billing Model Breakdown + its own rows in the tables; (4) a new separate "Hardware (one-time)" category (NOT folded into recurring/usage); (5) full list with edit + delete. Revenue = quantity × unit_price.
- **Backend (`server.py`):**
  - CRUD: `POST/GET/PUT/DELETE /api/revenue/adapters` (+`/{id}`). `AdapterInput` validates `month` (`^\d{4}-\d{2}$`), `quantity` (ge=1), `unit_price` (ge=0). `_resolve_adapter_entity` resolves entity name (+partner for locations) from MySQL; `_adapter_out` serializes. 404 for missing entity/id, 400 for invalid ObjectId, 422 for bad payload.
  - `_adapter_items_from_docs()` converts Mongo docs → revenue line items (`is_adapter=true`, plan "Hardware / Adapter"), honoring partner/location filters.
  - `_revenue_payload()` now takes `adapters`/`prev_adapters`, returns `hardware_revenue`, adds a 4th `hardware` billing_breakdown tile, includes adapter items in items/by_plan/by_partner/top_locations/direct-indirect and MoM change; `subscribed_locations` and ARPL stay subscription-only (not inflated by adapters).
  - `revenue()` handler fetches current+prev month adapters from Mongo and passes to payload. `revenue_trend()` converted to async and folds adapter revenue into the correct month/year buckets.
- **Frontend (`Revenue.jsx`):** `AdapterModal` (month, location/account toggle, searchable entity via `/filters`, quantity, unit price, note, live revenue preview); "HARDWARE / ADAPTER INVENTORY" section with add/edit/delete table; billing breakdown grid extended to 4 tiles; optimistic hardware/total update on delete to avoid tile lag.
- **Verified:** testing agent iteration_10 — backend 10/10 new + 16/16 iter9 regression (100%), frontend 100% (add/edit/delete cycle, billing tile, items table, baseline restore). Validation guards (422) confirmed via curl. All test adapter entries cleaned up (0 Mongo residue).
- Test file: `/app/backend/tests/test_iter10_adapter_inventory.py`.
- `server.py` ~2780 lines — router split (incl. an `adapters.py`) remains a P1 backlog item.


## Adapter Analytics (2026-06 — this session, follow-up)
- Added `GET /api/revenue/adapters/analytics?partner_id=&location_id=` — trailing 12 ET months of adapter units + revenue (respects the Revenue page partner/location filters) + `total_units`/`total_revenue`. Reuses `_adapter_items_from_docs` for filtering.
- Revenue.jsx: inside the Adapter Inventory section, an amber "Adapters Sold · <month>" KPI card (this-month units + revenue + 12-mo totals) and a recharts "Units Sold by Month · last 12" bar chart with an empty-state placeholder.
- Verified: analytics endpoint aggregates correctly (Jul 3u/$300 + Aug 7u/$350 = 10u/$650), reverts to 0 after cleanup; UI renders KPI + chart (screenshot confirmed); frontend compiles clean.


## Adapter parent-partner attribution fix (2026-06 — this session)
- Bug: account-tagged adapters stored `partner_id=None` → showed as "Direct" and dropped out of the total when filtering the Revenue page by a partner. Total Revenue hero card adapter revenue must reflect the selected month AND roll up to the entity's parent partner.
- Fix: `_resolve_adapter_entity` account branch now joins `accounts.partner_id → partners` (accounts table HAS partner_id) to resolve parent partner + name (locations already did). Backfilled the one existing doc (Manheim Corporate Account → partner 10).
- Verified via curl: July adapter now attributed to Manheim (partner 10); filtering by Manheim includes the $7,700, filtering by Car Dr excludes it; `by_partner` rolls it into Manheim's total; August (no adapters) stays $0 — month-specific confirmed.

## Manheim Code-Clear revenue in Revenue tab (2026-06 — this session)
- New revenue stream: each scan with `code_cleared=1` under the Manheim partner (all its locations) bills $1.05 (`MANHEIM_CODE_CLEAR_RATE`). Manheim-only; non-Manheim partner filters yield 0. Honors month + partner + location filters.
- Backend: `_code_clear_stats(scan_start, scan_end, partner_id, location_id)` (non-demo, non-deleted); folded into `_revenue_payload` total + prev-month MoM; new payload fields `code_clear_revenue`, `code_clear_count`, `code_clear_rate`. Also folded into the Revenue Growth trend (`_month_code_clear_revenue`) so trend matches the hero total.
- Frontend (Revenue.jsx): new "Code Cleared · Manheim" hero card (count + $ revenue, pink→orange), hero grid widened to 4 cols; Total Revenue card bottom line now shows subscription · adapters · code-clears count.
- Verified via curl + screenshot: Aug 2026 = 448 clears × $1.05 = $470.40 in total; Manheim filter includes it, Car Dr filter = 0.

## Fix: RB Global - IAA SDK scans missing on Dashboard partner filter (2026-06 — this session)
- Bug: selecting partner "RB Global - IAA" (id 9) on the Dashboard showed SDK scans = 0. Cause: IAA SDK scans carry `partner_sdk_id` (IAA SDK, id 1) but `partner_id = NULL`, so the `s.partner_id = 9` filter excluded them.
- Fix: `base_filters()` now, when partner == RB_GLOBAL_PARTNER_ID (9), uses `(s.partner_id = 9 OR s.partner_sdk_id IN (<IAA SDK ids>))` — mirroring the revenue attribution. Added cached `_iaa_sdk_ids()` helper (10-min TTL). This consistently attributes the IAA SDK channel to RB Global across all dashboard endpoints (stats, scans-by-location, daily/monthly trend, scan details).
- Verified via curl: partner 9 Aug 2026 → app 66 / SDK 817 / total 883 (was 66/0/66). Manheim (10) unchanged (SDK 0); no-filter unchanged. Frontend wiring confirmed (Dashboard passes partner_id to /dashboard/stats).
- Note: fix is in PREVIEW; production (hq.cardr.com) needs a redeploy to reflect it.

## Fix: RB Global revenue = (app + SDK) × $1.80 (2026-06 — this session)
- Two bugs corrected: (1) rate was $1.85 → now **$1.80** (`METERED_PARTNER_RATES[9]` and `IAA_SDK_RATE`); (2) RB Global APP scans were counted via location-membership (active/non-demo locations only), undercounting vs the Dashboard. Now counted as `partner_id=9 AND non-demo AND APP_ONLY`, grouped by location for the table — so revenue total exactly matches the Dashboard's RB Global (app + SDK).
- Applied in both `_build_revenue_items` (part C) and `_month_revenue_total` (part C) so the Revenue KPI, table, by_partner, and the Revenue Growth trend all agree.
- Verified via curl: Aug 2026 partner 9 → 888 scans (66 app + 822 SDK) × $1.80 = $1,598.40; matches Dashboard app+SDK; by_partner + trend consistent. Note: fix is in PREVIEW; production needs a redeploy.

## America's Auto Auction tiered billing (plan 41) — 2026-06 (this session)
- Plan "200 MIN PER MO 2.00 A SCAN" (plan_id 41, partner 12 America's Auto Auction): revenue = $200 minimum (covers first 100 scans) + $2/scan beyond 100 => `200 + max(0, scans-100)*2`.
- Billing cycle renews on the 27th. A calendar month's revenue uses the cycle that RENEWS in it: prior-month 27th 00:00 ET → this-month 27th 00:00 ET (covers the 26th). 100-scan threshold resets each cycle. Constants: `MIN_USAGE_PLAN_ID/BASE/INCLUDED/OVERAGE_RATE/RENEW_DAY`. Helpers `_min_usage_cycle_bounds`, `_min_usage_revenue`.
- Applied in `_build_revenue_items` (item branch, classified as hybrid "Minimum + Usage", renew date shown as the 27th) and `_month_revenue_total` (part A excludes plan 41; new part E adds min+usage) so KPI/table/by_partner/trend all agree.
- Verified via curl: Aug 2026 = 167 scans (Jul27–Aug26) → $200 + 67×$2 = $334.00; single row (no flat-$200 duplicate); trend partner 12 = Jun $200 / Jul $254 / Aug $334. Fix in PREVIEW; production needs redeploy.

## Min+usage cycle window column (2026-06 — this session)
- Added `cycle` field to min+usage revenue items (e.g. "Jul 27 – Aug 26") via `_min_usage_cycle_label`; shown as a small amber "Cycle: …" line under the Billing Model column in the Revenue table (only on plan-41 rows). Verified via curl.

## Adapter listing shows ALL sales (2026-06 — this session)
- Revenue → Adapter Inventory table now lists ALL adapter sales across every month (fetched via `/revenue/adapters` with no month filter), not just the selected month. Added a "Month" column; the current month's rows are highlighted with a "current" tag.
- KPI card ("Adapters Sold · <month>") and Total Revenue stay month-specific (KPI now filters `adapters` by activeMonth; optimistic delete only adjusts totals when the deleted entry belongs to the viewed month). Verified via screenshot (Aug current + Jul rows both shown; test entry cleaned up).

## DealersLink Reseller Billing (2026-08-11 — this session)
- **Dashboard default period → "Today"** (`Dashboard.jsx`: `defaults()`, `activePreset` and initial `useEffect` all now default to today).
- **Reseller billing engine** treats DealersLink (partner_id=3) as an INDIRECT / RESELLER channel:
  - Tiered commission on aggregate 100-scan-equivalent accounts: 1–20 acct = 20%, 21–50 = 25%, 51+ = 30% (editable via `/api/reseller/commissions`).
  - `NET_CARDR_REVENUE = GROSS_DEALERSLINK_SALES − COMMISSION` — the primary revenue KPI now shows NET (was gross).
  - `SPECIAL_ACCOUNT_PRICING` collection supports per-customer negotiated pricing (SPECIAL_PER_SCAN / FIXED_PACKAGE / PER_SCAN_UNCAPPED) with `commission_override`, `effective_date`, `expiration_date`, `active` flag. Specials take precedence over regular subscription pricing.
  - **OXMOOR Auto Group** seeded on startup (SPECIAL_PER_SCAN, 1,100 × $2.00 = $2,200 expected gross). Auto-links to MySQL location.id when found (matched location.id=170), else stored as virtual customer.
  - `PLAN_SCAN_MAP` Mongo config lets admins map plan_id → included_scans so 100-scan-equivalent counts can be computed per subscription without a MySQL schema change (`/api/reseller/plan-scans` GET/PUT).
  - **Audit snapshots**: `POST /api/reseller/dealerlink/lock {month}` writes an immutable snapshot of that month's rows + tier + commission to `dealerlink_invoices`; subsequent GETs return the snapshot until unlocked (`DELETE /api/reseller/dealerlink/lock/{month}`). Verified: locked-snapshot tier stays 20% after global tier changed to 40%; unlocked months reflect new tiers.
- **New MongoDB collections:** `reseller_commissions`, `special_account_pricing`, `plan_scan_map`, `dealerlink_invoices`.
- **New backend endpoints:** `GET/PUT /api/reseller/commissions`; `GET/POST/PUT/DELETE /api/reseller/special-accounts`; `GET/PUT /api/reseller/plan-scans`; `GET /api/reseller/dealerlink/monthly?month=`; `POST /api/reseller/dealerlink/lock`; `DELETE /api/reseller/dealerlink/lock/{month}`.
- **Updated `_revenue_payload`:** builds a full DealersLink report per month, exposes `net_cardr_revenue`, `dealerlink_gross_revenue`, `dealerlink_commission_dollars`, `dealerlink_commission_rate`, `dealerlink_account_equivalents`, `dealerlink_tier_label`, `indirect_gross_revenue`, `prev_net_cardr_revenue`. MoM `change_pct` and `gap_to_target` now compare NET-to-NET so reseller commission never inflates CarDr's economic revenue.
- **Frontend (`Revenue.jsx` + new `DealerLinkReport.jsx`):**
  - **Total Revenue hero** renamed → "NET CARDR REVENUE / MONTH"; headline shows net; sub-line shows `gross · − DL commission · code clears`; Projected uses net.
  - **Direct vs Indirect tile** upgraded to 3 columns: Direct · CarDr / Indirect · DealersLink Gross / Indirect · Net (after commission); shows tier label + AE count + commission %.
  - **DealersLink Monthly Billing Report** — 12-column table (Customer / Pricing Type / Package Size / Actual Scans / Active Sub Scans / 100-Scan Equiv / Gross / Comm % / Commission $ / Net CarDr Rev / Amount Due / Special) with summary footer (Total Active Customers, 100-Scan Equivalents, Gross, Commission, Net, Amount to Invoice) and a "Lock Invoice" / "Unlock" button.
  - **Reseller Settings** (collapsible): edit commission tiers (add/remove/rate) and full CRUD for Special Account Pricing (dedicated modal with all fields).
- **Verified via curl + screenshots** (self-test): Aug 2026 → gross $46,188 · 20% tier · $9,237.60 commission · **$36,950.40 net**. OXMOOR row: 48 actual scans × $2.00 = $96 gross → $76.80 net. Locked-invoice snapshot immutability confirmed. Dashboard defaults to "Today". No linting errors.

## DealersLink Plan → Scan Map auto-populated (2026-08-11, follow-up)
- **REVERTED (2026-08-11)** — User requested the plan-scan-map auto-population be undone. Rolled back:
  - `_build_dealerlink_report` no longer LEFT JOINs the `plans` table; falls back to `plan_map.get(plan_id, 0)` (empty by default).
  - Removed the startup seed that pre-populated `plan_scan_map` from MySQL.
  - Cleared the existing `plan_scan_map` Mongo document.
- **Current state**: only OXMOOR (special account) contributes to the 100-scan-equivalent count → 11.0 AE → 20% tier → $9,237.60 commission → **$61,946 net CarDr revenue**. Admins can still manually add plan mappings via `PUT /api/reseller/plan-scans` (Reseller Settings UI) if they later want other plans to count.

## Server.py Router Split (2026-08-11)
- Extracted the entire DealersLink reseller billing module from `server.py` into `/app/backend/routers/reseller.py` (~450 lines).
- New module contains all constants (`DEFAULT_DEALERLINK_TIERS`, `DEALERLINK_RESELLER_ID`), helpers (`_dealerlink_tiers`, `_pick_tier`, `_plan_scan_map`, `_special_active_in_month`, `_special_gross`, `_special_included_scans`, `_fetch_dealerlink_specials`, `_scans_by_location_month`, `_build_dealerlink_report`), Pydantic models (`TierRow`, `TiersInput`, `PlanScanRow`, `PlanScanInput`, `SpecialAccountInput`, `LockInput`), and all `/api/reseller/*` routes.
- Uses **lazy imports** via a `_srv()` helper to grab `db`, `fetch_all`, `fetch_one`, `get_current_user`, `run_in_threadpool`, `_month_bounds`, `REV_SUB_FILTER`, `DEALERSLINK_PARTNER_ID`, `BIZ_TZ` from `server.py` at request time — sidesteps circular-import failures.
- `server.py` reduced from **3,504 → 3,048 lines**. `_revenue_payload` now imports `_build_dealerlink_report` (and constants) from `routers.reseller` inline; the startup event delegates to `reseller.seed_dealerlink_defaults()`; `reseller.init(api_router)` binds the routes.
- **Regression verified**: `/api/dashboard/revenue` returns identical numbers (net $61,981, gross $46,188, commission $9,237.60, 20% tier). All `/api/reseller/*` endpoints work (tiers, specials CRUD, monthly report, lock/unlock). Hero card + full DealersLink Monthly Report render identically in the UI. No lint errors in either file.
- Future: `/api/revenue/adapters*` and `/api/reseller/dealerlink/*` are strong candidates for further splits into their own routers if the file grows again.

## America's Auto Auction → Calendar-Month Cycle + Hardware Tab + Collections Module (2026-08-12)

### 4. DealersLink named accounts with FIXED_ACCOUNT_COUNT overrides (2026-08-12)
- Added `fixed_account_count` field to `SpecialAccountInput` and `_special_out`. New helper `_special_account_equivalent(special)` uses it directly, overriding the derived-from-scans calc.
- Startup seed expanded to 3 named accounts (idempotent + backfill):
  - **Dutch Miller Kia CDJR of Charleston** — FIXED_PACKAGE $825, fac=3.00 (linked location.id=177)
  - **Lynch Auto Group** — FIXED_PACKAGE $900, fac=4.00 (linked location.id=149)
  - **OXMOOR Auto Group** — FIXED_PACKAGE $2,200 NET, fac=4.00 (originally SPECIAL_PER_SCAN, later corrected to FIXED_PACKAGE)
- **NET-of-commission override**: When a special has `fixed_account_count` set, commission auto-forces to 0 (the amount is already net per contract). Fixed counts still contribute to aggregate DealersLink AE for tier determination.
- Frontend `SpecialAccountModal` has "Fixed Account Count" input; Reseller Settings table has "Fixed Acct Count" column.

### 5. Default periods + Revenue chart + Battery Cold Scan + OBD Ultra Inventory (2026-08-12)
- **Manheim tab** default period → **prior calendar month** (was Today). New `priorMonthRange()` helper.
- **$ Received** — Collection tab renamed to "$ RECEIVED" in sidebar; default month → **prior calendar month** (was current). Route stays `/collection`.
- **Revenue tab**:
  - Hero card renamed "TOTAL REVENUE / MONTH" and shows **gross** (subs + per-scan + code clear + battery cold + hardware); DL commission line removed. Sub-line: `N code clears · $X · [M battery cold · $Y] · $Z hardware`. MoM + Target/Gap compare gross-to-gross again (matches KPI).
  - New **Battery Cold Scan Revenue** ($1.05 per `scans.coldscan_complete=1`, cross-partner) — helper `_cold_scan_stats` wraps the query in `try/except OperationalError 1054` so it returns $0 while the column is not yet live. `_revenue_payload` and monthly-trend helpers include it. Frontend hero sub-line auto-appears when `cold_scan_count > 0`.
  - New **"Revenue vs $ Received · Last 12 Months"** shaded bar chart component (`RevenueReceivedBar.jsx`) below the Revenue Growth trend. Uses gradient bars (Revenue = cyan, Received = green when full / red-tinted when pending). Data endpoint `GET /api/dashboard/revenue/received?months=12` returns per-month `{revenue, received, pending}`. Per finance policy, months < `2026-07` are treated as fully received.
- **Inventory tab** — new **OBD ULTRA · IN HAND** section (`OBDUltraSection` inside `Hardware.jsx`) with editable holder + quantity + note rows. Total in-hand card on right. Backend: new router `/app/backend/routers/inventory.py` — `GET/POST/PUT/DELETE /api/inventory/obd-ultra`. Auto-seeds 5 default holders on first load (Parry, Greg, Doug, Natasha, "On the way from RC"); admins can add custom holders via free-text input once defaults are exhausted.
- **Verified via screenshots + curl**:
  - Manheim default = 2026-07-01 → 2026-07-31 (prior month)
  - Collection default month = 2026-07 (prior)
  - Revenue hero = $72,837 gross with code-clear/hardware sub-line, no DL commission line
  - Revenue vs Received: Aug=$72,819 rev / $0 received / $72,819 pending; May=$82,790 rev / $82,790 received (pre-July auto-full)
  - OBD Ultra: 5 default holders seeded, editable rows, Add-holder flow ready
  - Cold scan: `coldscan_complete` column not yet in RDS; helper returns $0 gracefully; will auto-light-up when the column ships
- Added new `fixed_account_count` field to `SpecialAccountInput` (Pydantic) and `_special_out` (serializer).
- New helper `_special_account_equivalent(special)` — returns `fixed_account_count` if set, else `included_scans / 100`.
- `_build_dealerlink_report` now uses this override on both matched (customer_id linked to a MySQL sub) and virtual (no MySQL sub) special rows.
- Startup seed expanded to 3 named DealersLink accounts (idempotent + backfill for existing OXMOOR):
  - **Dutch Miller Kia CDJR of Charleston** — FIXED_PACKAGE $825, fixed_account_count=3.00 (auto-linked to MySQL location.id=177)
  - **Lynch Auto Group** — FIXED_PACKAGE $900, fixed_account_count=4.00 (auto-linked to MySQL location.id=149)
  - **OXMOOR Auto Group** — SPECIAL_PER_SCAN, fixed_account_count backfilled to 4.00 (existing row)
- Frontend `SpecialAccountModal` now has a "Fixed Account Count" input; Reseller Settings table gained a "Fixed Acct Count" column.
- **Verified via curl + screenshots**: Dutch Miller now $825 gross (was $1,179 sub-price), AE=3.00; Lynch $900 gross AE=4.00; OXMOOR AE=4.00; aggregate AE=11.00 (3+4+4) so tier stays 1–20 (20%). Aug 2026 report: gross $46,740, commission $9,348, **net $37,392**. Named accounts show SPECIAL badge in the monthly report.

### 1. America's Auto Auction cycle change
- `_min_usage_cycle_bounds` and `_min_usage_cycle_label` rewritten to use calendar-month windows (1st through last day of month) instead of the previous 27th-anchored cycle.
- Removed `MIN_USAGE_RENEW_DAY` constant. Renew date now shown as last day of month.
- Billing model label: `"$200 min (100 scans) + $2/scan over · renews monthly"`.
- Sales Revenue Trend automatically follows since it calls `_min_usage_revenue`.
- Verified: Aug 2026 America's revenue = $260 (100 base + 80 overage scans × $2).

### 2. Hardware / Adapter Inventory as its own sidebar tab
- New sidebar entry `HARDWARE` (Cpu icon), route `/hardware`, page `/app/frontend/src/pages/Hardware.jsx`.
- Moved the Adapter KPI, "Add Adapter" button, 12-mo units-sold trend bar chart, the CRUD table, and modal off `Revenue.jsx` → dedicated `/hardware` page with its own month/partner/location filters.
- Revenue KPIs still count adapter revenue toward the Total (backend unchanged); only the CRUD/table moved.
- `Revenue.jsx` cleanup: removed `AdapterTip`, `AdapterModal` components, `adapters`/`analytics`/`showModal`/`editing` state, `deleteAdapter`, and the adapter-inventory JSX (~200 lines).

### 3. Collections module
- New backend router `/app/backend/routers/collections.py` and new page `/app/frontend/src/pages/Collection.jsx` (with `PaymentModal`, `AdjustmentModal`, `PartnerDetailDrawer`, `StatusBadge`, `SummaryCard`).
- **Per-partner** monthly collection tracking (aggregates all locations under a partner).
- **Live recompute** of amount_due each request — reuses `_build_revenue_items`, `_code_clear_stats`, `_adapter_items_from_docs` and `_build_dealerlink_report`. DealersLink uses **NET CarDr revenue** (post-commission) matching the DealersLink Monthly Billing Report.
- Mongo collection `collections` stores `{partner_id, month, payments: [], adjustments: [], created_at, updated_at}`; payments and adjustments are immutable audit-appended (never overwritten).
- Status auto-derived: `Pending` (received=0) / `Partial` (0 < received < due) / `Received` (received ≥ due).
- Endpoints:
  - `GET /api/collections?month=&partner_id=&status=&search=` — table + summary
  - `POST /api/collections/payment` — record a payment (amount, date, reference, notes)
  - `POST /api/collections/adjustment` — signed manual adjustment (amount + reason)
  - `GET /api/collections/{partner_id}/history?months=12` — 12-month history + overall performance
- Frontend features:
  - Month selector (12 back / current / 2 forward), status filter, partner/ID search
  - 4 summary cards: Partners, Total Due, Total Received, Total Pending (with collection %)
  - Sortable table (partner, amount_due, received, pending, status, latest_payment)
  - Default sort: Pending → Partial → Received (outstanding first)
  - Per-row "Payment" button opens modal with preview (updated received / remaining pending)
  - Per-row Adjustments button opens signed-amount + reason modal
  - Click partner name → drawer with 12-mo history table, current month detail, payment log, and adjustment audit trail
- Verified via curl + screenshots: 5 partners in Aug 2026 (DealersLink NET $36,953.60, Car Dr $12,259, Manheim $11,255.70, RB Global $1,926, America's $260); $5,000 partial payment on Manheim → status Partial, Collection % 8.0%.



## 2026-Feb Session — DealerLink billing spec + Overdue + CSV + PDF invoice
### 1. DealerLink commission logic aligned to spec
Rule: tier is picked by TOTAL account-equivalents (standard + fixed) — 1-20 = 20%, 21-50 = 25%, 51+ = 30%. Commission is applied **only** to STANDARD gross revenue. `FIXED_PACKAGE` accounts contribute their AE to the tier calculation but their fixed revenue passes through 100% to CarDr (no commission deducted). New summary fields exposed in `/api/reseller/dealerlink/monthly`:
- `standard_customers`, `fixed_package_customers`
- `standard_account_equivalents`, `fixed_package_account_equivalents`
- `standard_gross_revenue`, `fixed_package_revenue`
- `standard_net_cardr_revenue`, `amount_due_cardr`
`DealerLinkReport.jsx` renders a "commission recap" panel above the table displaying the standard vs FIXED_PACKAGE breakdown, active customer split, total AE with std/fixed split, tier %, and the amount due to CarDr.

### 2. DealersLink branded PDF invoice
`GET /api/reseller/dealerlink/pdf?month=YYYY-MM` streams a landscape LETTER PDF built with ReportLab. Uses CarDr brand palette (violet/magenta gradient banner, dark backgrounds, emerald totals) matching the frontend logo. Sections: brand header, Bill From / Bill To / Invoice #, four-card summary, revenue recap ladder (Standard Gross → Commission → Standard Net → FIXED_PACKAGE Rev → Total Due), full customer detail table with FIXED_PACKAGE rows highlighted, commission-rule footer. Frontend "PDF" button in `DealerLinkReport` triggers download.

### 3. Overdue Alerts on $ Received
New endpoint `GET /api/collections/overdue?months=12` scans recent months, computes per-line days-past-due based on the last day of the billing month + `due_days` global setting, and buckets outstanding balances into `30-59`, `60-89`, `90+`. Response includes per-bucket amount/count/lines (partner, month, pending, days_overdue, due_date) + `top_partners` aggregate. `OverdueAlerts` React component sits at the top of `Collection.jsx` and renders three gradient cards (rose / orange / amber) listing the highest-value overdue partner-months.

Configurable payment terms via new endpoints:
- `GET /api/collections/settings` → `{due_days}` (default 15)
- `PUT /api/collections/settings` body `{due_days: int}` — global Net-N terms
- `PUT /api/collections/due-date` body `{partner_id, month, due_date}` — per-row override
Settings modal in Collection.jsx (gear icon next to the download button).

### 4. Payment CSV export
`GET /api/collections/export?month=YYYY-MM` streams a CSV with three sections: the $ Received row table (partner, amounts, status, due date, days overdue, bucket, latest payment), the Payment Log (every recorded payment), and the Adjustment Log. Filename: `received_report_YYYY-MM.csv`. Triggered from a "Download month report" button in Collection.jsx.

### 5. Files touched
- `/app/backend/routers/reseller.py` — new `_render_dealerlink_pdf`; `_build_dealerlink_report` split standard vs fixed; new `/reseller/dealerlink/pdf` route.
- `/app/backend/routers/collections.py` — `_compute_due` / `_overdue_bucket` / `_due_days_setting` helpers; new routes `/collections/overdue`, `/collections/export`, `/collections/settings` (GET/PUT), `/collections/due-date` (PUT); `_row_for_partner` returns `due_date` / `days_overdue` / `overdue_bucket`.
- `/app/backend/requirements.txt` — added `reportlab==5.0.0`.
- `/app/frontend/src/components/DealerLinkReport.jsx` — PDF button, commission recap panel with std/fixed breakdown.
- `/app/frontend/src/pages/Collection.jsx` — `OverdueAlerts`, `SettingsModal`, CSV download, gear-icon settings toggle.

### Verified via curl
- `/api/reseller/dealerlink/monthly?month=2026-01` returns full new summary (standard_gross $36,566, commission $7,313.20, standard_net $29,252.80, fixed_pkg_rev $3,925, amount_due $33,177.80).
- `/api/reseller/dealerlink/pdf` returns 18KB `%PDF-1.4` bytes.
- `/api/collections/export?month=2026-01` returns 3-section CSV (summary + payment log + adjustment log).
- `/api/collections/overdue?months=6` returns 3 populated buckets (30-59: $77k / 60-89: $67k / 90+: $53k) with top_partners rollup.

### Backlog
- Deploy live to hq.cardr.com (user-triggered from Emergent deploy button after preview verification).
- Continue extracting `server.py` endpoints into `routers/` (adapters).

## 2026-Feb — DealerLink Progressive Commission + Logo
### Progressive/slab commission engine (corrected)
- AE now derived from subscription price/package, NOT actual scans:
  $499/mo → 1.00 AE (100-scan), $249/mo → 0.50 AE (50-scan), $109/mo → 0.25 AE (25-scan).
- Tier is progressive/slab (not single attained tier): first 20 AE @ 20%, AE 21–50 @ 25%, AE 51+ @ 30%.
- Slab distribution uses TOTAL AE (std + fixed). Blended weighted rate is applied to STANDARD gross revenue.
- FIXED_PACKAGE revenue still passes through 100% (0% commission on those rows).
- New summary fields: `blended_rate`, `commission_structure` ("Progressive · 20% / 25% / 30%"), `commission_slabs` (list of {min_ae, max_ae, ae, rate, revenue_share, commission}).
- Verified Aug 2026: 27×$499 + 100×$249 + 60×$109 = 187 std subs → 92 std AE. Fixed = 11 AE. Total = 103 AE.
  Slabs: 20/30/53 AE. Blended 26.60%. Commission $11,947.98. Standard Net $32,965.02. Fixed Rev $3,925.
  **Total Due CarDr: $36,890.02**.

### PDF invoice branding
- Uses CarDr official logo (`/app/backend/static/cardr_logo.jpg`) top-left of the header band.
- Progressive Commission Slabs table added between Summary Cards and Revenue Recap: 5-column table showing AE range · Volume · Rate · Standard Rev Share · Commission, with a totals row at the bottom.
- Revenue recap footnote updated to include price → AE mapping rationale.

### Files touched
- `/app/backend/routers/reseller.py` — added `_ae_from_subscription_price`, `_progressive_commission`; rewrote `_build_dealerlink_report` to use progressive slabs; PDF renderer uses logo image + progressive slabs table.
- `/app/frontend/src/components/DealerLinkReport.jsx` — Commission Tier card renamed → "Commission Structure" (Progressive · 20% / 25% / 30%); added 3-card Progressive Commission Slabs breakdown; per-row Comm% now 1-decimal (26.6%).
- `/app/backend/static/cardr_logo.jpg` — new brand asset (14.8 KB).

## 2026-Feb — server.py Refactor (adapters extraction)
- New router `/app/backend/routers/adapters.py` (193 lines) — extracted `AdapterInput`, `_resolve_adapter_entity`, `_adapter_out`, and all five CRUD/analytics routes (`GET /revenue/adapters`, `GET /revenue/adapters/analytics`, `POST /revenue/adapters`, `PUT /revenue/adapters/{id}`, `DELETE /revenue/adapters/{id}`).
- Registered in `server.py` alongside reseller/collections/inventory routers.
- `_adapter_items_from_docs` intentionally stays in server.py — still called by revenue payload builder + collections/reseller (via `srv._adapter_items_from_docs`).
- **server.py reduced from 3,115 → 2,980 lines** (now under 3k line target).
- Verified: `/api/revenue/adapters` list/analytics/create/update/delete all functional; DealerLink monthly report and Aug 2026 total revenue ($73,018.05) unchanged after refactor.

## 2026-Feb — Dashboard 3-Bucket Total Scans
- `/api/dashboard/stats` now returns three scan buckets instead of the legacy APP+SDK split:
  - `scans_pay_per_use` — APP scans from metered partners (Manheim, RB Global/IAA)
  - `scans_subscription` — APP scans from subscription partners (DealersLink direct + everyone else)
  - `scans_sdk` — SDK scans (partner_sdk_id set) — also technically pay-per-use per billing, but displayed as its own bucket
- Legacy `scans_period` (= APP) and `app_plus_sdk` fields retained for backwards compat.
- `AppSdkDonut` upgraded to a 3-slice donut (PAY-PER-USE blue, SUBSCRIPTION violet, SDK teal) with 3-row legend.
- `StatCards` TOTAL SCANS card subtitle updated: "Pay-Per-Use + Subscription + SDK · current period".
- Dashboard header updated: "Pay-Per-Use + Sub + SDK Scans".
- Verified (This Quarter Aug 2026): 1,404 total = 1,075 (77%) PPU + 177 (13%) Sub + 152 (11%) SDK.

## 2026-Feb — DealerLink Tier-by-Tier Per-Customer Progressive Commission
Replaced the blended-rate application with **true tier-by-tier per-customer allocation**. Every standard customer now shows the exact contractual rate for the tier its AE falls in (20% / 25% / 30%). No customer displays a 26.6% blended rate anywhere in the dashboard or PDF.

### Engine changes (`routers/reseller.py`)
- Removed `_progressive_commission` (blended).
- New `_apply_progressive_commission_to_rows(rows, tiers)` walks rows in deterministic order (FIXED first by name, then STANDARD by customer_id) and assigns per-row commission based on exact slab position:
  - `_row_progressive_segments(start_ae, row_ae, tiers)` returns tier segments for each row.
  - Boundary-crossing rows return >1 segment → labeled "20% / 25% Split" (or 25/30 Split).
  - FIXED_PACKAGE rows always get `commission_rate=None`, `commission_label="FIXED"`, `commission_dollars=0`, `tier_index=0`.
- Each row now carries: `ae_start`, `ae_end`, `tier_index` (0=fixed, 1/2/3=tiers), `commission_segments`, `commission_rate`, `commission_label`, `is_split`.
- Summary `blended_rate` is derived after the fact (total_commission / standard_gross) and labeled "Effective blended · informational only" — never used per-row.
- Rows are returned in deterministic order for stable tier grouping in the UI.

### Verified Aug 2026 distribution
- FIXED: 3 rows, Tier 1 (20%): 13 rows, Split (20/25%): 1 row, Tier 2 (25%): 42 rows, Tier 3 (30%): 131 rows.
- Total commission: $12,277.38 · Standard net: $32,635.62 · Fixed rev: $3,925 · **Total Due CarDr $36,560.62**.
- Zero rows use the blended rate as their contractual rate ✓.

### Frontend (`DealerLinkReport.jsx`)
- Customer table now renders tier group headers (FIXED PACKAGE ACCOUNTS / TIER 1 · AE 1–20 · 20% / TIER 2 / TIER 3).
- Each row shows `commission_label` ("20%" / "25%" / "30%" / "FIXED" / "20% / 25% Split") — no blended %.
- New "DealerLink Progressive Commission Policy" info banner sits below the summary cards.
- Commission Structure card text updated: "Effective blended X% · informational only".
- SPLIT + FIXED badges in the Special column.

### PDF (`_render_dealerlink_pdf`)
- New prominent purple-bordered **DEALERLINK COMMISSION POLICY** box on page 1 (right below the four summary cards).
- Customer detail table grouped by tier — visible section headers ("TIER 1 · AE 1-20 · 20% commission · commission $897.30").
- FIXED rows show "FIXED" in Comm % column with violet highlight; SPLIT rows show "20% / 25% Split" with amber highlight.
- Blended % surfaced only in the slab-summary totals row (labeled "Blended 27.34%") — never per-customer.

## 2026-Feb — Dashboard Bucket Rate Cards
- `/api/dashboard/stats` now returns per-bucket revenue alongside scan counts:
  - `revenue_pay_per_use` = Manheim scans × $1.25 + RB Global APP scans × $1.80 (contractual)
  - `revenue_sdk` = SDK scans × $1.80 (RB Global IAA SDK contract)
  - `revenue_subscription_est` = subscription scans × $4.99/scan retail approximation (marked "est")
- `AppSdkDonut` now accepts `revPayPerUse` / `revSubscription` / `revSdk` and renders a per-row $ figure with brand-tinted colors on the right side of the legend.
- Verified (Today): 1,115 PPU / $1.4k · 185 SUB / $923 est · 157 SDK / $283.
- Deployment agent status = **PASS**. Ready for user-triggered deploy to hq.cardr.com.

## 2026-Feb — Bulk Mark Received (audit-safe)
- New backend endpoint `POST /api/collections/bulk-receive` body `{through_month, dry_run}`:
  - Sweeps every partner-month with `pending > 0` from ~24 months prior up through the target month inclusive.
  - Appends a synthetic payment record (`{amount: pending, payment_date: last-day-of-month, reference: "BULK · marked received through <month>", recorded_by: user, bulk_run: true}`) — preserves partial-payment history, only pays the remaining balance.
  - Dry-run returns a preview (rows_updated, partners_updated, total_marked_received) without writing.
  - Fully audit-trailed via existing collections.payments log.
- Frontend: new "DANGER ZONE · BULK MARK RECEIVED" section in the Settings modal on the $ Received tab. Preview → typed "MARK RECEIVED" confirmation → commit. Toast shows summary.
- **Preview verified**: through 2026-06 committed → 62 invoices / 5 partners / $763,289.37 marked received. May 2026 now shows 100% collection, July 2026 unchanged (still pending).

## 2026-Feb — Historical DealersLink Invoice + Authoritative Override
User reported the July 2026 DealersLink invoice was wrong ($34,658 vs authoritative INVDL0034 = $38,803.04). Root cause: MySQL only stores recurring `subscription_price` ($109/$249/$499) — no proration or historical snapshots — and the report was deducting DealersLink commission from the "invoice total" (violates the resale arrangement).

### Fixes
- **Historical Invoice Total is now `SUM(subscription_price)` with NO commission deducted.** Exposed as `summary.invoice_total`. This is what CarDr bills DealersLink.
- **Commission moved to a subordinate "Internal Commission Analytics" section.** Same numbers, clearly labeled as informational, no longer part of the invoice.
- **Package Summary + Reconciliation panel** added to the DealerLink report: rolls up rows into an Order Summary by plan_name / customer_name (fixed rows), with invariant check `package_summary_total == customer_rollup_total`.
- **Authoritative-override endpoint** — `PUT /api/reseller/dealerlink/authoritative {month, authoritative_total, invoice_number, note}` (and `GET/DELETE`). When set, the report shows the authoritative amount as the primary invoice_total, exposes the computed as `computed_invoice_total`, and surfaces the delta as `reconciliation.variance` with `status=VARIANCE`.
- **Revenue Hero Card** — `data-testid=kpi-total-revenue` now shows "Net Revenue to CarDr / Month" using `data.net_cardr_revenue` (net of DealersLink commission), not the gross figure.
- **OXMOOR / Lynch / Dutch Miller** — confirmed correctly identified as `pricing_type=FIXED_PACKAGE`, `commission_label=FIXED`, `commission_dollars=$0` (verified in tests).

### Testing (iteration_11 — testing_agent verified)
- 13/13 backend pytest tests pass (`/app/backend/tests/test_iter11_dealerlink_invoice.py`)
- Frontend E2E all sections verified: hero KPI label, Historical Invoice Total card, Reconciliation banner, Order Summary table, Internal Commission Analytics subordinate placement, FIXED PACKAGE ACCOUNTS row group.
- One backend bug caught + fixed during testing: `float(None)` on override clear (endpoint now checks None before `float()` conversion).
- Post-test hygiene: DL Custom rows with `package_size=0` now fall back to customer_name so Lynch/Dutch Miller surface distinctly instead of collapsing into "DL Custom-?".

### Data Reality Documented
The MySQL live subscriptions table reflects TODAY's state — not the July 2026 point-in-time snapshot. Live count of 100/50/25 scan subs differs from the historical invoice by a few subscriptions (churn since July). CarDr's actual billing system (external to hq.cardr.com) is the source of truth. HQ can now surface both:
  1. The computed rollup (best-effort MySQL reconstruction)
  2. The authoritative amount (admin-entered, from the external system)
with the variance made visible for audit.

## 2026-Feb — Location Subscription Overrides (America's Auto Auction-Greer)
- Reason: MySQL `subscriptions` table has no row for America's Auto Auction-Greer (location_id=659), so the Revenue UI only showed Atlanta. MySQL is READ-ONLY.
- Solution: New MongoDB collection `location_subs_override` — admin-writable subscription rows merged into the revenue engine at read time.
- Seeded automatically on backend startup (idempotent `$setOnInsert`): Greer → plan 41 (200 MIN PER MO 2.00 A SCAN), $200 base + $2/scan over 100, start_date 2026-07-01.
- Sync in-memory cache (60s TTL) via `_load_loc_sub_overrides_sync` — Motor is async-only but the revenue engine runs synchronously in threadpool. Cache is invalidated on POST/DELETE.
- New endpoints: `GET/POST/DELETE /api/revenue/location-overrides` (admin CRUD).
- MySQL takes precedence — if a location already has a MySQL subscription row for the target month, the Mongo override is skipped (no double-billing).
- Verified via testing_agent iteration_12: **July 2026 AAA total = $892** (Greer $534 + Atlanta $358); Aug = $560; Jun 2026 (pre-start_date) = $200 (Atlanta only). 10/10 pytest pass.
