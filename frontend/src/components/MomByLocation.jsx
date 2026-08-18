import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { TrendingUp, TrendingDown, GitCompareArrows } from "lucide-react";

const fmt = (n) => (n ?? 0).toLocaleString();

export function MomByLocation({ locations = [] }) {
  const [locationId, setLocationId] = useState(null);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api.get("/dashboard/mom-by-location", { params: locationId ? { location_id: locationId } : {} })
      .then((r) => { if (alive) setData(r.data); })
      .catch(() => { if (alive) setData(null); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [locationId]);

  const change = data?.change_pct;
  const up = change != null && change >= 0;
  const delta = data ? (data.this_month - data.last_month) : 0;

  return (
    <div
      className="rounded-2xl glass border border-[#25304a] p-6 animate-rise"
      data-testid="mom-by-location"
    >
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mb-5">
        <div className="flex items-center gap-2">
          <span className="rounded-lg p-2" style={{ background: "linear-gradient(135deg,#f59e0b,#ef4444)" }}>
            <GitCompareArrows size={18} className="text-white" />
          </span>
          <div>
            <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm">MONTH-OVER-MONTH CHANGE BY LOCATION</h3>
            <p className="text-[11px] text-slate-400">{data?.this_label} vs {data?.last_label} · APP + SDK</p>
          </div>
        </div>
        <select
          data-testid="mom-location-select"
          value={locationId || ""}
          onChange={(e) => setLocationId(e.target.value ? Number(e.target.value) : null)}
          className="rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2.5 outline-none focus:border-[#4f8dfd] cursor-pointer appearance-none min-w-[220px]"
          style={{ backgroundImage: "url(\"data:image/svg+xml;charset=UTF-8,%3csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%238a99b5' stroke-width='2'%3e%3cpath d='M6 9l6 6 6-6'/%3e%3c/svg%3e\")", backgroundRepeat: "no-repeat", backgroundPosition: "right 0.6rem center", backgroundSize: "1rem" }}
        >
          <option value="">All Locations</option>
          {locations.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
        </select>
      </div>

      {loading ? (
        <div className="h-28 flex items-center justify-center text-slate-400 text-sm">Loading…</div>
      ) : !data ? (
        <div className="h-28 flex items-center justify-center text-slate-400 text-sm">No data available</div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
          <div className="rounded-xl bg-white/5 border border-white/10 p-4" data-testid="mom-last-month">
            <div className="text-[11px] uppercase tracking-widest text-slate-400">{data.last_label}</div>
            <div className="font-display text-3xl font-bold text-slate-200 mt-1">{fmt(data.last_month)}</div>
          </div>
          <div className="rounded-xl bg-white/5 border border-white/10 p-4" data-testid="mom-this-month">
            <div className="text-[11px] uppercase tracking-widest text-slate-400">{data.this_label}</div>
            <div className="font-display text-3xl font-bold text-white mt-1">{fmt(data.this_month)}</div>
          </div>
          <div
            className={`rounded-xl p-4 border ${up ? "bg-emerald-500/10 border-emerald-500/30" : "bg-rose-500/10 border-rose-500/30"}`}
            data-testid="mom-change"
          >
            <div className="text-[11px] uppercase tracking-widest text-slate-400">Change</div>
            <div className={`flex items-center gap-2 mt-1 ${up ? "text-emerald-300" : "text-rose-300"}`}>
              {up ? <TrendingUp size={26} /> : <TrendingDown size={26} />}
              <span className="font-display text-3xl font-bold">
                {change == null ? "—" : `${up ? "+" : ""}${change}%`}
              </span>
            </div>
            <div className="text-[11px] text-slate-400 mt-1">
              {delta >= 0 ? "+" : ""}{fmt(delta)} scans vs last month
            </div>
          </div>
        </div>
      )}
    </div>
  );
}
