import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { StatCards } from "@/components/StatCards";
import { Filters } from "@/components/Filters";
import { PartnerVolumeChart, PeriodComparisonChart, MonthlyTrendChart } from "@/components/ScanCharts";
import { MomByLocation } from "@/components/MomByLocation";
import { MomLocationRanking } from "@/components/MomLocationRanking";
import { DbStatusBadge } from "@/components/DbStatusBadge";
import { Activity, CircleCheckBig, ShieldAlert } from "lucide-react";

const today = () => new Date().toLocaleDateString("en-CA");
const iso = (d) => d.toLocaleDateString("en-CA");

const PRESETS = [
  { key: "today", label: "Today" },
  { key: "week", label: "This Week" },
  { key: "month", label: "This Month" },
  { key: "quarter", label: "This Quarter" },
];

function presetRange(key) {
  const d = new Date();
  if (key === "today") return [iso(d), iso(d)];
  if (key === "week") { const s = new Date(d); s.setDate(d.getDate() - d.getDay()); return [iso(s), iso(d)]; }
  if (key === "month") return [iso(new Date(d.getFullYear(), d.getMonth(), 1)), iso(d)];
  if (key === "quarter") { const q = Math.floor(d.getMonth() / 3); return [iso(new Date(d.getFullYear(), q * 3, 1)), iso(d)]; }
  return [iso(d), iso(d)];
}

const defaults = () => {
  const [from, to] = presetRange("today");
  return {
    partner_id: null,
    account_id: null,
    location_id: null,
    user_id: null,
    module: null,
    search: "",
    from_date: from,
    to_date: to,
  };
};

const dimParams = (f) => {
  const p = {};
  ["partner_id", "account_id", "location_id", "user_id"].forEach((k) => { if (f[k]) p[k] = f[k]; });
  if (f.module) p.module = f.module;
  return p;
};

const toParams = (f) => {
  const p = { from_date: f.from_date, to_date: f.to_date, ...dimParams(f) };
  if (f.search) p.search = f.search;
  return p;
};

export default function Dashboard() {
  const [filterData, setFilterData] = useState({ partners: [], accounts: [], locations: [], users: [], modules: [] });
  const [draft, setDraft] = useState(defaults());
  const [applied, setApplied] = useState(defaults());

  const [stats, setStats] = useState(null);
  const [byPartner, setByPartner] = useState([]);
  const [daily, setDaily] = useState([]);
  const [monthly, setMonthly] = useState([]);
  const [comparison, setComparison] = useState(null);
  const [monthComparison, setMonthComparison] = useState(null);
  const [activePreset, setActivePreset] = useState("today");

  const [loadingAgg, setLoadingAgg] = useState(true);

  useEffect(() => {
    api.get("/filters").then((r) => {
      setFilterData(r.data);
      const et = r.data.server_today;
      if (et) {
        setDraft((d) => ({ ...d, from_date: et, to_date: et }));
        setApplied((a) => ({ ...a, from_date: et, to_date: et }));
        // Month-to-date comparison for the "Scans This Month" card (selector-independent).
        const mStart = et.slice(0, 8) + "01";
        api.get("/dashboard/period-comparison", { params: { from_date: mStart, to_date: et } })
          .then((c) => setMonthComparison(c.data)).catch(() => {});
      }
    }).catch(() => {});
  }, []);

  const loadAggregates = useCallback(async (f) => {
    setLoadingAgg(true);
    const params = toParams(f);
    const dim = dimParams(f);
    try {
      const [s, p, d, m, c] = await Promise.all([
        api.get("/dashboard/stats", { params }),
        api.get("/dashboard/scans-by-partner", { params }),
        api.get("/dashboard/daily-trend", { params: dim }),
        api.get("/dashboard/monthly-trend", { params: dim }),
        api.get("/dashboard/period-comparison", { params: { from_date: f.from_date, to_date: f.to_date } }),
      ]);
      setStats(s.data);
      setByPartner(p.data);
      setDaily(d.data);
      setMonthly(m.data);
      setComparison(c.data);
    } catch (e) {
      toast.error("Could not load dashboard metrics. Please retry.");
    } finally {
      setLoadingAgg(false);
    }
  }, []);

  useEffect(() => { loadAggregates(applied); }, [applied, loadAggregates]);

  const onChange = (field, val) => setDraft((d) => ({ ...d, [field]: val }));
  const onSearch = () => { setActivePreset(null); setApplied({ ...draft }); };
  const onClear = () => { const d = defaults(); setActivePreset("today"); setDraft(d); setApplied(d); };

  const onPreset = (key) => {
    const [from, to] = presetRange(key);
    setActivePreset(key);
    setDraft((d) => ({ ...d, from_date: from, to_date: to }));
    setApplied((a) => ({ ...a, from_date: from, to_date: to }));
  };

  const onLocationClick = (loc) => {
    const next = { ...applied, location_id: loc.id };
    setDraft((d) => ({ ...d, location_id: loc.id }));
    setApplied(next);
    toast.success(`Filtering metrics for ${loc.name}`);
  };

  const headerTotal = useMemo(() => (stats ? stats.app_plus_sdk.toLocaleString() : "…"), [stats]);
  const dateLabel = useMemo(() => {
    const f = applied.from_date, t = applied.to_date;
    if (!f) return "";
    return f === t ? f : `${f} → ${t}`;
  }, [applied]);

  return (
    <div className="p-6 lg:p-8 space-y-6 max-w-[1600px] mx-auto">
      <DbStatusBadge className="mb-1" />
      {/* Executive header */}
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-4 border-b border-white/10 pb-5">
        <div className="flex items-center gap-3">
          <span className="rounded-xl p-2.5 shadow-lg" style={{ background: "linear-gradient(135deg,#4f8dfd,#22d3ee)" }}>
            <Activity size={22} className="text-white" />
          </span>
          <div>
            <h1 className="font-display text-2xl sm:text-3xl font-extrabold tracking-tight text-white leading-none">
              CarDr Scan Intelligence Dashboard
            </h1>
            <p className="text-[11px] uppercase tracking-[0.22em] text-slate-400 mt-1.5">
              Executive Overview · {dateLabel}
            </p>
          </div>
        </div>
        <div className="text-left sm:text-right" data-testid="header-total-scans">
          <div className="text-[11px] font-semibold uppercase tracking-[0.25em] text-slate-400">
            <span className="text-white">Pay-Per-Use</span> + <span className="text-[#a78bfa]">Sub</span> + <span className="text-[#22d3ee]">SDK</span> Scans
          </div>
          <div className="font-display text-5xl sm:text-6xl font-extrabold text-white leading-none mt-1 animate-countpop">
            {headerTotal}
          </div>
        </div>
      </div>

      {/* Global period selector (item 4) */}
      <div className="flex flex-wrap items-center gap-2" data-testid="period-selector">
        {PRESETS.map((p) => (
          <button
            key={p.key}
            data-testid={`period-${p.key}`}
            onClick={() => onPreset(p.key)}
            className={`rounded-full px-4 py-1.5 text-[13px] font-semibold transition-colors border ${
              activePreset === p.key
                ? "text-white border-transparent shadow"
                : "text-slate-300 border-white/10 hover:bg-white/5"
            }`}
            style={activePreset === p.key ? { background: "linear-gradient(135deg,#0A84FF,#2563eb)" } : {}}
          >
            {p.label}
          </button>
        ))}
        <span className={`rounded-full px-4 py-1.5 text-[13px] font-semibold border ${
          activePreset === null ? "text-white border-transparent shadow" : "text-slate-400 border-white/10"
        }`} style={activePreset === null ? { background: "linear-gradient(135deg,#7c3aed,#c026d3)" } : {}}>
          Custom Range (use filters below)
        </span>
      </div>

      <StatCards
        stats={stats}
        loading={loadingAgg}
        monthly={monthly}
        comparison={monthComparison}
        onLocationClick={onLocationClick}
        activeLocationId={applied.location_id}
      />

      {/* Code cleared & arbitration risk reports (respects active filters) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
        <div className="rounded-2xl p-5 text-white shadow-xl border border-white/10 flex items-center gap-4 animate-rise"
          style={{ background: "linear-gradient(135deg,#0d9488,#15803d)" }} data-testid="stat-code-cleared">
          <span className="rounded-xl bg-white/15 p-3"><CircleCheckBig size={26} className="text-white" /></span>
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-[0.2em] opacity-85">Code Cleared</div>
            <div className="font-display text-4xl font-extrabold leading-none mt-1">
              {loadingAgg ? "…" : (stats?.code_cleared ?? 0).toLocaleString()}
            </div>
            <div className="text-[11px] uppercase tracking-widest opacity-65 mt-1">
              {loadingAgg ? "" : `${(stats?.code_cleared ?? 0).toLocaleString()} clears · $${(stats?.code_cleared ?? 0).toLocaleString()} revenue`}
            </div>
          </div>
        </div>
        <div className="rounded-2xl p-5 text-white shadow-xl border border-white/10 flex items-center gap-4 animate-rise"
          style={{ background: "linear-gradient(135deg,#b45309,#be123c)", animationDelay: "70ms" }} data-testid="stat-arbitration-reports">
          <span className="rounded-xl bg-white/15 p-3"><ShieldAlert size={26} className="text-white" /></span>
          <div>
            <div className="text-[11px] font-semibold uppercase tracking-[0.2em] opacity-85">Arbitration Risk Reports Generated</div>
            <div className="font-display text-4xl font-extrabold leading-none mt-1">
              {loadingAgg ? "…" : (stats?.arbitration_reports ?? 0).toLocaleString()}
            </div>
            <div className="text-[11px] uppercase tracking-widest opacity-65 mt-1">
              {loadingAgg ? "" : `${(stats?.arbitration_reports ?? 0).toLocaleString()} reports · $${((stats?.arbitration_reports ?? 0) * 3).toLocaleString()} revenue`}
            </div>
          </div>
        </div>
      </div>

      {/* Month-over-month change by location */}
      <MomByLocation locations={filterData.locations} />

      {/* Top & bottom 10 locations by month-over-month growth */}
      <MomLocationRanking onLocationClick={onLocationClick} />

      {/* Trends — moved above filters for a CEO-first view */}
      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <PeriodComparisonChart data={comparison} loading={loadingAgg} />
        <MonthlyTrendChart data={monthly} loading={loadingAgg} />
      </div>

      {/* Single, larger Scan Volume by Partner */}
      <PartnerVolumeChart data={byPartner} loading={loadingAgg} />

      <Filters
        data={filterData}
        value={draft}
        onChange={onChange}
        onSearch={onSearch}
        onClear={onClear}
        loading={loadingAgg}
      />
    </div>
  );
}
