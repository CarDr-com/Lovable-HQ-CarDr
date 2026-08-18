import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { TrendingUp, TrendingDown, Crown, ArrowDownWideNarrow, Sparkles } from "lucide-react";

const fmt = (n) => (n ?? 0).toLocaleString();

function GrowthBadge({ pct, isNew }) {
  if (isNew) {
    return (
      <span className="inline-flex items-center gap-1 rounded-full bg-cyan-500/15 border border-cyan-400/30 text-cyan-300 text-xs font-bold px-2.5 py-1">
        <Sparkles size={12} /> NEW
      </span>
    );
  }
  if (pct == null) {
    return <span className="text-slate-500 text-xs font-semibold">—</span>;
  }
  const up = pct >= 0;
  return (
    <span
      className={`inline-flex items-center gap-1 rounded-full text-xs font-bold px-2.5 py-1 border ${
        up
          ? "bg-emerald-500/15 border-emerald-400/30 text-emerald-300"
          : "bg-rose-500/15 border-rose-400/30 text-rose-300"
      }`}
    >
      {up ? <TrendingUp size={12} /> : <TrendingDown size={12} />}
      {up ? "+" : ""}
      {pct}%
    </span>
  );
}

function Row({ rank, item, onLocationClick }) {
  return (
    <button
      type="button"
      onClick={() => onLocationClick?.(item)}
      data-testid={`mom-rank-row-${item.id}`}
      className="w-full text-left grid grid-cols-[auto_1fr_auto] items-center gap-3 rounded-xl bg-white/[0.03] hover:bg-white/[0.07] border border-white/10 px-3 py-2.5 transition-colors"
    >
      <span className="flex h-7 w-7 items-center justify-center rounded-lg bg-white/5 text-slate-300 text-xs font-bold tabular-nums">
        {rank}
      </span>
      <div className="min-w-0">
        <div className="truncate text-sm font-semibold text-slate-100">{item.name}</div>
        <div className="text-[11px] text-slate-400 tabular-nums">
          {fmt(item.this_month)} now · {fmt(item.last_month)} prior
        </div>
      </div>
      <GrowthBadge pct={item.change_pct} isNew={item.is_new} />
    </button>
  );
}

function RankCard({ title, subtitle, icon, gradient, rows, loading, empty, onLocationClick, testid }) {
  return (
    <div
      className="rounded-2xl glass border border-[#25304a] p-6 animate-rise flex flex-col"
      data-testid={testid}
    >
      <div className="flex items-center gap-2 mb-4">
        <span className="rounded-lg p-2" style={{ background: gradient }}>
          {icon}
        </span>
        <div>
          <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm">{title}</h3>
          <p className="text-[11px] text-slate-400">{subtitle}</p>
        </div>
      </div>
      {loading ? (
        <div className="h-48 flex items-center justify-center text-slate-400 text-sm">Loading…</div>
      ) : !rows || rows.length === 0 ? (
        <div className="h-48 flex items-center justify-center text-slate-400 text-sm">{empty}</div>
      ) : (
        <div className="space-y-2">
          {rows.map((r, i) => (
            <Row key={r.id} rank={i + 1} item={r} onLocationClick={onLocationClick} />
          ))}
        </div>
      )}
    </div>
  );
}

export function MomLocationRanking({ onLocationClick }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    api
      .get("/dashboard/mom-locations", { params: { limit: 10 } })
      .then((r) => { if (alive) setData(r.data); })
      .catch(() => { if (alive) setData(null); })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, []);

  const subtitle = data
    ? `${data.this_label} (1–${data.as_of_day}) vs ${data.last_label} (1–${data.as_of_day}) · APP + SDK · active only`
    : "Month-to-date vs same range last month";

  return (
    <div className="grid grid-cols-1 lg:grid-cols-2 gap-6" data-testid="mom-location-ranking">
      <RankCard
        testid="mom-top-locations"
        title="TOP 10 GROWTH LOCATIONS"
        subtitle={subtitle}
        icon={<Crown size={18} className="text-white" />}
        gradient="linear-gradient(135deg,#10b981,#22d3ee)"
        rows={data?.top}
        loading={loading}
        empty="No data available"
        onLocationClick={onLocationClick}
      />
      <RankCard
        testid="mom-bottom-locations"
        title="BOTTOM 10 GROWTH LOCATIONS"
        subtitle={subtitle}
        icon={<ArrowDownWideNarrow size={18} className="text-white" />}
        gradient="linear-gradient(135deg,#f59e0b,#ef4444)"
        rows={data?.bottom}
        loading={loading}
        empty="No data available"
        onLocationClick={onLocationClick}
      />
    </div>
  );
}
