import {
  BarChart, Bar, XAxis, YAxis, Tooltip, ResponsiveContainer, Cell,
  AreaChart, Area, CartesianGrid, PieChart, Pie,
  LineChart, Line, ReferenceLine, Legend,
} from "recharts";
import { TrendingUp, TrendingDown, CalendarDays, BarChart3, LineChart as LineIcon } from "lucide-react";

const fmt = (n) => (n ?? 0).toLocaleString();
const PARTNER_COLORS = ["#4f8dfd", "#22d3ee", "#9b6dff", "#34d399", "#fbbf24", "#fb7185", "#60a5fa", "#2dd4bf", "#c084fc", "#f59e0b"];
export const C_CURRENT = "#0A84FF";
export const C_PRIOR = "#94a3b8";
export const C_TARGET = "#00C896";

export function AppSdkDonut({ payPerUse = 0, subscription = 0, sdk = 0,
                              revPayPerUse = 0, revSubscription = 0, revSdk = 0 }) {
  const total = payPerUse + subscription + sdk;
  const data = [
    { name: "PAY-PER-USE", value: payPerUse },
    { name: "SUBSCRIPTION", value: subscription },
    { name: "SDK", value: sdk },
  ];
  const COLORS = ["#0A84FF", "#a78bfa", "#00C896"];
  const pct = (v) => (total > 0 ? Math.round((v / total) * 100) : 0);
  const usd = (n) => {
    const v = Math.round(n || 0);
    if (v >= 1e6) return "$" + (v / 1e6).toFixed(1) + "M";
    if (v >= 1e3) return "$" + (v / 1e3).toFixed(1) + "k";
    return "$" + v.toLocaleString("en-US");
  };
  return (
    <div className="flex items-center gap-4">
      <div className="relative" style={{ width: 116, height: 116 }} data-testid="app-sdk-donut">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={total > 0 ? data : [{ name: "none", value: 1 }]} dataKey="value"
              innerRadius={40} outerRadius={56} paddingAngle={total > 0 ? 3 : 0} stroke="none"
              startAngle={90} endAngle={-270}>
              {(total > 0 ? data : [{}]).map((_, i) => (
                <Cell key={i} fill={total > 0 ? COLORS[i] : "rgba(255,255,255,0.2)"} />
              ))}
            </Pie>
          </PieChart>
        </ResponsiveContainer>
        <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
          <span className="font-display text-2xl font-extrabold leading-none">{fmt(total)}</span>
          <span className="text-[9px] uppercase tracking-widest opacity-70 mt-0.5">total</span>
        </div>
      </div>
      <div className="space-y-1.5 flex-1 min-w-0">
        <div className="flex items-center gap-2" data-testid="donut-legend-ppu">
          <span className="h-2.5 w-2.5 rounded-sm shrink-0" style={{ background: COLORS[0] }} />
          <span className="text-[10.5px] tracking-wide opacity-85 whitespace-nowrap">PAY-PER-USE</span>
          <span className="ml-auto flex items-baseline gap-1.5">
            <span className="font-display font-bold text-[12px] tabular-nums">{fmt(payPerUse)}</span>
            <span className="text-[9.5px] opacity-70">({pct(payPerUse)}%)</span>
          </span>
          <span className="font-display font-extrabold text-[11.5px] tabular-nums text-[#7dd3fc] w-14 text-right" data-testid="donut-rev-ppu">{usd(revPayPerUse)}</span>
        </div>
        <div className="flex items-center gap-2" data-testid="donut-legend-sub">
          <span className="h-2.5 w-2.5 rounded-sm shrink-0" style={{ background: COLORS[1] }} />
          <span className="text-[10.5px] tracking-wide opacity-85 whitespace-nowrap">SUBSCRIPTION</span>
          <span className="ml-auto flex items-baseline gap-1.5">
            <span className="font-display font-bold text-[12px] tabular-nums">{fmt(subscription)}</span>
            <span className="text-[9.5px] opacity-70">({pct(subscription)}%)</span>
          </span>
          <span className="font-display font-extrabold text-[11.5px] tabular-nums text-[#c4b5fd] w-14 text-right" data-testid="donut-rev-sub" title="Estimated at $4.99/scan retail">{usd(revSubscription)}<span className="text-[8px] opacity-60 ml-0.5">est</span></span>
        </div>
        <div className="flex items-center gap-2" data-testid="donut-legend-sdk">
          <span className="h-2.5 w-2.5 rounded-sm shrink-0" style={{ background: COLORS[2] }} />
          <span className="text-[10.5px] tracking-wide opacity-85 whitespace-nowrap">SDK</span>
          <span className="ml-auto flex items-baseline gap-1.5">
            <span className="font-display font-bold text-[12px] tabular-nums">{fmt(sdk)}</span>
            <span className="text-[9.5px] opacity-70">({pct(sdk)}%)</span>
          </span>
          <span className="font-display font-extrabold text-[11.5px] tabular-nums text-[#6ee7b7] w-14 text-right" data-testid="donut-rev-sdk">{usd(revSdk)}</span>
        </div>
      </div>
    </div>
  );
}

function ChartShell({ icon: Icon, iconColor, title, children, testid }) {
  return (
    <div className="rounded-2xl glass border border-[#25304a] p-5" data-testid={testid}>
      <div className="flex items-center gap-2 mb-4">
        <Icon size={18} style={{ color: iconColor }} />
        <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm">{title}</h3>
      </div>
      {children}
    </div>
  );
}

function TrendTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="rounded-lg bg-[#0d1322] border border-[#2c3850] px-3 py-2 shadow-xl">
      <div className="text-xs text-slate-400">{d.label}</div>
      <div className="font-display font-bold text-white">{fmt(d.total)} scans</div>
    </div>
  );
}

const Empty = ({ msg }) => <div className="h-72 flex items-center justify-center text-slate-400 text-sm">{msg}</div>;

export function DailyTrendChart({ data, loading }) {
  return (
    <ChartShell icon={CalendarDays} iconColor="#22d3ee" title="DAILY SCAN TREND — THIS MONTH (APP + SDK)" testid="chart-daily-trend">
      {loading ? <Empty msg="Loading…" /> : (data || []).length === 0 ? <Empty msg="No data this month" /> : (
        <ResponsiveContainer width="100%" height={300}>
          <AreaChart data={data} margin={{ top: 8, right: 12, left: -10, bottom: 40 }}>
            <defs>
              <linearGradient id="dailyFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#22d3ee" stopOpacity={0.5} />
                <stop offset="100%" stopColor="#22d3ee" stopOpacity={0.03} />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" vertical={false} />
            <XAxis dataKey="label" angle={-40} textAnchor="end" interval={2} tick={{ fill: "#8a99b5", fontSize: 10 }} height={50} />
            <YAxis tick={{ fill: "#8a99b5", fontSize: 11 }} />
            <Tooltip content={<TrendTooltip />} cursor={{ stroke: "#22d3ee", strokeWidth: 1 }} />
            <Area type="monotone" dataKey="total" stroke="#22d3ee" strokeWidth={2.5} fill="url(#dailyFill)" />
          </AreaChart>
        </ResponsiveContainer>
      )}
    </ChartShell>
  );
}

function CompareTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  return (
    <div className="rounded-lg bg-[#0d1322] border border-[#2c3850] px-3 py-2 shadow-xl">
      <div className="text-xs text-slate-400 mb-1">{label}</div>
      {payload.filter((p) => p.dataKey !== "target").map((p) => (
        <div key={p.dataKey} className="text-sm font-bold" style={{ color: p.color }}>
          {p.name}: {fmt(p.value)}
        </div>
      ))}
    </div>
  );
}

function MiniStat({ label, value, accent }) {
  return (
    <div className="rounded-lg bg-white/10 border border-white/15 px-2.5 py-1.5">
      <div className="text-[9px] uppercase tracking-widest opacity-70">{label}</div>
      <div className={`font-display font-bold text-sm mt-0.5 tabular-nums ${accent || ""}`}>{value}</div>
    </div>
  );
}

export function PeriodComparisonChart({ data, loading }) {
  const points = (data?.points || []).map((p) => ({ ...p, target: data?.daily_target || null }));
  const growth = data?.growth_pct;
  const up = growth == null ? true : growth >= 0;
  return (
    <ChartShell icon={LineIcon} iconColor={C_CURRENT} title="DAILY SCAN TREND — CURRENT vs PRIOR PERIOD" testid="chart-period-comparison">
      {loading ? <Empty msg="Loading…" /> : points.length === 0 ? <Empty msg="No data in range" /> : (
        <>
          <div className="flex flex-wrap items-center gap-x-6 gap-y-2 mb-3">
            <div><span className="text-[10px] uppercase tracking-widest text-slate-400">Current</span>
              <div className="font-display text-xl font-bold" style={{ color: C_CURRENT }} data-testid="pc-current-total">{fmt(data?.current_total)}</div></div>
            <div><span className="text-[10px] uppercase tracking-widest text-slate-400">Prior</span>
              <div className="font-display text-xl font-bold text-slate-400" data-testid="pc-prior-total">{fmt(data?.prior_total)}</div></div>
            {growth != null && (
              <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-bold ${up ? "bg-emerald-500/15 text-emerald-300" : "bg-rose-500/15 text-rose-300"}`} data-testid="pc-growth">
                {up ? <TrendingUp size={13} /> : <TrendingDown size={13} />}{up ? "+" : ""}{growth}%
              </span>
            )}
            {data?.best_day && <span className="text-xs text-slate-400">Best day: <b className="text-white">{data.best_day.label}</b> ({fmt(data.best_day.value)})</span>}
            {data?.projected_month_end != null && <span className="text-xs text-slate-400">Projected EOM: <b style={{ color: C_TARGET }}>{fmt(data.projected_month_end)}</b></span>}
          </div>
          <ResponsiveContainer width="100%" height={280}>
            <LineChart data={points} margin={{ top: 8, right: 12, left: -10, bottom: 40 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" vertical={false} />
              <XAxis dataKey="label" angle={-40} textAnchor="end" interval={Math.max(0, Math.floor(points.length / 12))} tick={{ fill: "#8a99b5", fontSize: 10 }} height={50} />
              <YAxis tick={{ fill: "#8a99b5", fontSize: 11 }} />
              <Tooltip content={<CompareTooltip />} />
              <Legend wrapperStyle={{ fontSize: 11 }} />
              {data?.daily_target > 0 && <ReferenceLine y={data.daily_target} stroke={C_TARGET} strokeDasharray="6 4" strokeWidth={1.5} label={{ value: "Target", fill: C_TARGET, fontSize: 10, position: "right" }} />}
              <Line type="monotone" dataKey="prior" name="Prior period" stroke={C_PRIOR} strokeWidth={2} strokeDasharray="5 4" dot={false} />
              <Line type="monotone" dataKey="current" name="Current period" stroke={C_CURRENT} strokeWidth={2.5} dot={false} />
            </LineChart>
          </ResponsiveContainer>
        </>
      )}
    </ChartShell>
  );
}

export function CompactComparison({ data }) {
  const points = (data?.points || []).map((p) => ({ ...p, target: data?.daily_target || null }));
  return (
    <div>
      <ResponsiveContainer width="100%" height={84}>
        <LineChart data={points} margin={{ top: 4, right: 4, left: 4, bottom: 0 }}>
          {data?.daily_target > 0 && <ReferenceLine y={data.daily_target} stroke={C_TARGET} strokeDasharray="4 3" strokeWidth={1.5} />}
          <Line type="monotone" dataKey="prior" stroke="#ffffff80" strokeWidth={1.5} strokeDasharray="4 3" dot={false} />
          <Line type="monotone" dataKey="current" stroke="#ffffff" strokeWidth={2} dot={false} />
          <Tooltip content={<CompareTooltip />} />
        </LineChart>
      </ResponsiveContainer>
      <div className="grid grid-cols-3 gap-1.5 mt-2">
        <MiniStat label="Best Day" value={data?.best_day ? fmt(data.best_day.value) : "—"} />
        <MiniStat label="Daily Avg" value={fmt(data?.daily_average)} />
        <MiniStat label="Projected" value={fmt(data?.projected_month_end)} accent="text-emerald-300" />
        <MiniStat label="Target" value={data?.monthly_target ? fmt(data.monthly_target) : "—"} />
        <MiniStat label="Achieved" value={data?.achievement_pct != null ? `${data.achievement_pct}%` : "—"} accent="text-emerald-300" />
        <MiniStat label="Days" value={fmt(data?.days)} />
      </div>
    </div>
  );
}

export function MonthlyTrendChart({ data, loading }) {
  return (
    <ChartShell icon={BarChart3} iconColor="#9b6dff" title="MONTHLY SCAN VOLUME — LAST 12 MONTHS (APP + SDK)" testid="chart-monthly-trend">
      {loading ? <Empty msg="Loading…" /> : (data || []).length === 0 ? <Empty msg="No data" /> : (
        <ResponsiveContainer width="100%" height={300}>
          <BarChart data={data} margin={{ top: 8, right: 12, left: -10, bottom: 40 }}>
            <defs>
              <linearGradient id="monthFill" x1="0" y1="0" x2="0" y2="1">
                <stop offset="0%" stopColor="#b58bff" />
                <stop offset="100%" stopColor="#7c3aed" />
              </linearGradient>
            </defs>
            <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" vertical={false} />
            <XAxis dataKey="label" angle={-40} textAnchor="end" interval={0} tick={{ fill: "#8a99b5", fontSize: 10 }} height={50} />
            <YAxis tick={{ fill: "#8a99b5", fontSize: 11 }} />
            <Tooltip content={<TrendTooltip />} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
            <Bar dataKey="total" fill="url(#monthFill)" radius={[6, 6, 0, 0]} />
          </BarChart>
        </ResponsiveContainer>
      )}
    </ChartShell>
  );
}

export function PartnerVolumeChart({ data, loading }) {
  const chartData = (data || []).map((d) => ({ ...d, short: d.name.length > 18 ? d.name.slice(0, 18) + "…" : d.name }));
  return (
    <ChartShell icon={TrendingUp} iconColor="#4f8dfd" title="SCAN VOLUME BY PARTNER" testid="chart-scans-by-partner">
      {loading ? <Empty msg="Loading…" /> : chartData.length === 0 ? <Empty msg="No data in selected range" /> : (
        <ResponsiveContainer width="100%" height={340}>
          <BarChart data={chartData} margin={{ top: 8, right: 12, left: -10, bottom: 70 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" vertical={false} />
            <XAxis dataKey="short" angle={-35} textAnchor="end" interval={0} tick={{ fill: "#8a99b5", fontSize: 11 }} height={90} />
            <YAxis tick={{ fill: "#8a99b5", fontSize: 11 }} />
            <Tooltip content={<TrendTooltip />} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
            <Bar dataKey="total" radius={[6, 6, 0, 0]}>
              {chartData.map((_, i) => <Cell key={i} fill={PARTNER_COLORS[i % PARTNER_COLORS.length]} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </ChartShell>
  );
}
