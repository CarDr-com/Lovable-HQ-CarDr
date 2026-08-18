import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend, Cell } from "recharts";
import { TrendingUp } from "lucide-react";

const usd0 = (n) => "$" + (n ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
const usd2 = (n) => "$" + (n ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });

function Tip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const p = payload[0].payload;
  const rate = p.revenue > 0 ? (p.received / p.revenue) * 100 : 0;
  return (
    <div className="rounded-lg bg-[#0d1322] border border-[#2c3850] px-3 py-2 shadow-xl">
      <div className="text-xs text-slate-400">{label}</div>
      <div className="text-cyan-300 font-display font-bold text-sm">Revenue: {usd2(p.revenue)}</div>
      <div className="text-emerald-300 font-display font-bold text-sm">Received: {usd2(p.received)}</div>
      {p.pending > 0 && <div className="text-rose-300 text-xs">Pending: {usd2(p.pending)}</div>}
      <div className="text-[10px] text-slate-500 mt-1">{rate.toFixed(0)}% collected</div>
    </div>
  );
}

/** Shaded side-by-side bar chart: Revenue vs $ Received per month. Assumes pre-July
 * 2026 payments were received in full (per finance policy). */
export function RevenueReceivedBar({ months = 12 }) {
  const [points, setPoints] = useState([]);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    setLoading(true);
    api.get("/dashboard/revenue/received", { params: { months } })
      .then((r) => setPoints(r.data.points || []))
      .catch(() => setPoints([]))
      .finally(() => setLoading(false));
  }, [months]);

  const totalRev = points.reduce((s, p) => s + p.revenue, 0);
  const totalRecv = points.reduce((s, p) => s + p.received, 0);
  const overallRate = totalRev > 0 ? (totalRecv / totalRev) * 100 : 0;

  return (
    <div className="rounded-2xl glass border border-[#25304a] p-5" data-testid="revenue-received-chart">
      <div className="flex flex-wrap items-center justify-between gap-3 mb-3">
        <div className="flex items-center gap-2">
          <TrendingUp size={14} className="text-cyan-300" />
          <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm uppercase">Revenue vs $ Received · last {months} months</h3>
        </div>
        <div className="flex gap-4 text-[11px]">
          <span className="text-slate-400">Total revenue <b className="text-cyan-300 font-display">{usd0(totalRev)}</b></span>
          <span className="text-slate-400">Received <b className="text-emerald-300 font-display">{usd0(totalRecv)}</b></span>
          <span className="text-slate-400">Rate <b className="text-white font-display">{overallRate.toFixed(1)}%</b></span>
        </div>
      </div>
      {loading ? (
        <div className="h-[260px] flex items-center justify-center text-slate-400 text-sm">Loading…</div>
      ) : points.length === 0 ? (
        <div className="h-[260px] flex items-center justify-center text-slate-500 text-sm">No data</div>
      ) : (
        <ResponsiveContainer width="100%" height={280}>
          <BarChart data={points} margin={{ top: 8, right: 8, left: -12, bottom: 0 }} barGap={4}>
            <defs>
              <linearGradient id="revGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.95} />
                <stop offset="100%" stopColor="#0891b2" stopOpacity={0.55} />
              </linearGradient>
              <linearGradient id="recvGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#34d399" stopOpacity={0.95} />
                <stop offset="100%" stopColor="#059669" stopOpacity={0.55} />
              </linearGradient>
              <linearGradient id="pendGrad" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#f87171" stopOpacity={0.55} />
                <stop offset="100%" stopColor="#e11d48" stopOpacity={0.35} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" vertical={false} />
            <XAxis dataKey="short" tick={{ fill: "#8a99b5", fontSize: 11 }} axisLine={false} tickLine={false} />
            <YAxis tick={{ fill: "#8a99b5", fontSize: 10 }} axisLine={false} tickLine={false}
              tickFormatter={(v) => v >= 1000 ? `$${(v / 1000).toFixed(0)}k` : `$${v}`} width={48} />
            <Tooltip content={<Tip />} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
            <Legend wrapperStyle={{ fontSize: 11, paddingTop: 6 }} iconType="circle" />
            <Bar name="Revenue" dataKey="revenue" fill="url(#revGrad)" radius={[6, 6, 0, 0]} maxBarSize={36} />
            <Bar name="$ Received" dataKey="received" fill="url(#recvGrad)" radius={[6, 6, 0, 0]} maxBarSize={36}>
              {points.map((p, i) => (
                <Cell key={i} fill={p.pending > 0 ? "url(#pendGrad)" : "url(#recvGrad)"} />
              ))}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
      <p className="text-[10px] text-slate-500 mt-2">
        Assumes payments prior to July 2026 were received in full · post-July uses actual $ Received from the $ Received module.
      </p>
    </div>
  );
}
