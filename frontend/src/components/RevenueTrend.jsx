import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { BarChart, Bar, Cell, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";
import { TrendingUp } from "lucide-react";

const usd = (n) => "$" + (n ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 });

const yearSelectCls =
  "rounded-lg bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-1.5 outline-none focus:border-[#4f8dfd] cursor-pointer appearance-none";
const yearSelectStyle = {
  backgroundImage: "url(\"data:image/svg+xml;charset=UTF-8,%3csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%238a99b5' stroke-width='2'%3e%3cpath d='M6 9l6 6 6-6'/%3e%3c/svg%3e\")",
  backgroundRepeat: "no-repeat", backgroundPosition: "right 0.5rem center", backgroundSize: "0.9rem", paddingRight: "1.8rem",
};

function TrendTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg bg-[#0d1322] border border-[#2c3850] px-3 py-2 shadow-xl">
      <div className="text-xs text-slate-400">{label}</div>
      <div className="font-display font-bold text-white text-lg">{usd(payload[0].value)}</div>
    </div>
  );
}

function ToggleBtn({ active, onClick, children, testid }) {
  return (
    <button
      type="button" onClick={onClick} data-testid={testid}
      className={`px-3 py-1.5 rounded-lg text-xs font-bold tracking-wide transition-colors ${
        active ? "bg-[#4f8dfd] text-white" : "text-slate-400 hover:text-slate-200"
      }`}
    >
      {children}
    </button>
  );
}

export function RevenueTrend({ partnerId, locationId }) {
  const [mode, setMode] = useState("monthly");
  const [year, setYear] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    const params = { mode };
    if (mode === "monthly" && year) params.year = year;
    if (partnerId) params.partner_id = partnerId;
    if (locationId) params.location_id = locationId;
    api.get("/dashboard/revenue/trend", { params })
      .then((r) => { if (alive) { setData(r.data); if (!year) setYear(String(r.data.year)); } })
      .catch(() => { if (alive) setData(null); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [mode, year, partnerId, locationId]);

  const points = data?.points || [];

  return (
    <div className="rounded-2xl glass border border-[#25304a] p-5" data-testid="revenue-trend">
      <div className="flex flex-col sm:flex-row sm:items-center sm:justify-between gap-3 mb-4">
        <div className="flex items-center gap-2">
          <TrendingUp size={18} className="text-emerald-400" />
          <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm">REVENUE GROWTH</h3>
        </div>
        <div className="flex items-center gap-3">
          {mode === "monthly" && (
            <select
              data-testid="trend-year-select" className={yearSelectCls} style={yearSelectStyle}
              value={year} onChange={(e) => setYear(e.target.value)}
            >
              {(data?.years || []).map((y) => <option key={y} value={y}>{y}</option>)}
            </select>
          )}
          <div className="flex items-center gap-1 rounded-xl bg-[#141b2d] border border-[#2c3850] p-1">
            <ToggleBtn active={mode === "monthly"} onClick={() => setMode("monthly")} testid="trend-mode-monthly">Monthly</ToggleBtn>
            <ToggleBtn active={mode === "yearly"} onClick={() => setMode("yearly")} testid="trend-mode-yearly">Yearly</ToggleBtn>
          </div>
        </div>
      </div>
      {loading ? (
        <div className="h-72 flex items-center justify-center text-slate-400 text-sm">Loading trend…</div>
      ) : points.length === 0 ? (
        <div className="h-72 flex items-center justify-center text-slate-400 text-sm">No data</div>
      ) : (
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={points} margin={{ top: 10, right: 16, left: 8, bottom: 4 }}>
            <defs>
              <linearGradient id="revTrendBar" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#34d399" stopOpacity={1} />
                <stop offset="100%" stopColor="#0d9488" stopOpacity={0.85} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" vertical={false} />
            <XAxis dataKey="label" tick={{ fill: "#8a99b5", fontSize: 12 }} axisLine={{ stroke: "#2c3850" }} tickLine={false} />
            <YAxis tick={{ fill: "#8a99b5", fontSize: 11 }} tickFormatter={usd} axisLine={false} tickLine={false} width={60} />
            <Tooltip content={<TrendTooltip />} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
            <Bar dataKey="revenue" radius={[6, 6, 0, 0]} maxBarSize={64}>
              {points.map((_, i) => <Cell key={i} fill="url(#revTrendBar)" />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </div>
  );
}
