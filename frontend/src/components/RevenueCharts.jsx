import {
  PieChart, Pie, Cell, ResponsiveContainer, Tooltip,
  BarChart, Bar, XAxis, YAxis, CartesianGrid,
} from "recharts";
import { PieChart as PieIcon, BarChart3 } from "lucide-react";

const COLORS = ["#4f8dfd", "#22d3ee", "#9b6dff", "#34d399", "#fbbf24", "#fb7185", "#60a5fa", "#2dd4bf", "#c084fc", "#f59e0b"];
const usd = (n) => "$" + (n ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 });

function Shell({ icon: Icon, color, title, children, testid }) {
  return (
    <div className="rounded-2xl glass border border-[#25304a] p-5" data-testid={testid}>
      <div className="flex items-center gap-2 mb-4">
        <Icon size={18} style={{ color }} />
        <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm">{title}</h3>
      </div>
      {children}
    </div>
  );
}

function RevTooltip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="rounded-lg bg-[#0d1322] border border-[#2c3850] px-3 py-2 shadow-xl">
      <div className="text-xs text-slate-400">{d.name}</div>
      <div className="font-display font-bold text-white">{usd(d.value)}</div>
    </div>
  );
}

const Empty = () => <div className="h-72 flex items-center justify-center text-slate-400 text-sm">No revenue in this period</div>;

export function RevenueByPlanDonut({ data = [] }) {
  const total = data.reduce((s, d) => s + d.value, 0);
  return (
    <Shell icon={PieIcon} color="#22d3ee" title="REVENUE BY PLAN" testid="revenue-by-plan">
      {data.length === 0 ? <Empty /> : (
        <div className="flex flex-col sm:flex-row items-center gap-5">
          <div className="relative shrink-0" style={{ width: 200, height: 200 }}>
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie data={data} dataKey="value" nameKey="name" innerRadius={62} outerRadius={92} paddingAngle={2} stroke="none">
                  {data.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
                </Pie>
                <Tooltip content={<RevTooltip />} />
              </PieChart>
            </ResponsiveContainer>
            <div className="absolute inset-0 flex flex-col items-center justify-center pointer-events-none">
              <span className="font-display text-xl font-extrabold text-white leading-none">{usd(total)}</span>
              <span className="text-[9px] uppercase tracking-widest text-slate-400 mt-1">total / mo</span>
            </div>
          </div>
          <div className="flex-1 w-full space-y-1.5 max-h-[200px] overflow-y-auto">
            {data.map((d, i) => (
              <div key={d.name} className="flex items-center gap-2 text-sm" data-testid={`plan-legend-${i}`}>
                <span className="h-2.5 w-2.5 rounded-sm shrink-0" style={{ background: COLORS[i % COLORS.length] }} />
                <span className="text-slate-300 truncate flex-1">{d.name}</span>
                <span className="font-display font-bold text-slate-100">{usd(d.value)}</span>
              </div>
            ))}
          </div>
        </div>
      )}
    </Shell>
  );
}

export function RevenueBar({ data = [], title }) {
  const chartData = data.map((d) => ({ ...d, short: d.name.length > 20 ? d.name.slice(0, 20) + "…" : d.name }));
  return (
    <Shell icon={BarChart3} color="#9b6dff" title={title} testid="revenue-bar">
      {chartData.length === 0 ? <Empty /> : (
        <ResponsiveContainer width="100%" height={320}>
          <BarChart data={chartData} layout="vertical" margin={{ top: 4, right: 16, left: 8, bottom: 4 }}>
            <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" horizontal={false} />
            <XAxis type="number" tick={{ fill: "#8a99b5", fontSize: 11 }} tickFormatter={usd} />
            <YAxis type="category" dataKey="short" width={150} tick={{ fill: "#8a99b5", fontSize: 11 }} />
            <Tooltip content={<RevTooltip />} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
            <Bar dataKey="value" radius={[0, 6, 6, 0]}>
              {chartData.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
            </Bar>
          </BarChart>
        </ResponsiveContainer>
      )}
    </Shell>
  );
}
