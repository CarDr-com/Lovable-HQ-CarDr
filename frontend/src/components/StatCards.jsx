import { CalendarRange, MapPin, TrendingUp, TrendingDown, ScanLine } from "lucide-react";
import { AppSdkDonut, CompactComparison } from "@/components/ScanCharts";

const fmt = (n) => (n ?? 0).toLocaleString();

export function StatCards({ stats, loading, monthly, comparison, onLocationClick, activeLocationId }) {
  const ppu = stats?.scans_pay_per_use ?? 0;
  const sub = stats?.scans_subscription ?? 0;
  const sdk = stats?.scans_sdk ?? 0;
  const total = ppu + sub + sdk;

  let mom = null;
  if (monthly && monthly.length >= 2) {
    const last = monthly[monthly.length - 1].total;
    const prev = monthly[monthly.length - 2].total;
    if (prev > 0) mom = ((last - prev) / prev) * 100;
  }
  const momUp = mom != null && mom >= 0;

  return (
    <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-5">
      {/* TOTAL SCANS + doughnut */}
      <div
        className="rounded-2xl p-6 text-white shadow-xl animate-rise relative overflow-hidden min-h-[330px] flex flex-col border border-white/10"
        style={{ background: "linear-gradient(150deg,#2563eb,#0891b2)" }}
        data-testid="stat-total-scans"
      >
        <ScanLine size={80} className="absolute -right-3 -top-3 opacity-[0.12]" strokeWidth={1.4} />
        <div className="text-[12px] font-semibold tracking-[0.22em] uppercase opacity-85">Total Scans</div>
        <div className="mt-2 font-display text-6xl font-extrabold leading-none animate-countpop">{fmt(total)}</div>
        <div className="text-[11px] uppercase tracking-widest opacity-65 mt-1.5">Pay-Per-Use + Subscription + SDK · current period</div>
        <div className="flex-1 flex items-center mt-3">
          <AppSdkDonut
            payPerUse={ppu} subscription={sub} sdk={sdk}
            revPayPerUse={stats?.revenue_pay_per_use ?? 0}
            revSubscription={stats?.revenue_subscription_est ?? 0}
            revSdk={stats?.revenue_sdk ?? 0} />
        </div>
      </div>

      {/* SCANS THIS MONTH + MoM + sparkline */}
      <div
        className="rounded-2xl p-6 text-white shadow-xl animate-rise relative overflow-hidden min-h-[330px] flex flex-col border border-white/10"
        style={{ background: "linear-gradient(150deg,#7c3aed,#c026d3)", animationDelay: "70ms" }}
        data-testid="stat-scans-this-month"
      >
        <CalendarRange size={80} className="absolute -right-3 -top-3 opacity-[0.12]" strokeWidth={1.4} />
        <div className="text-[12px] font-semibold tracking-[0.22em] uppercase opacity-85">Scans This Month</div>
        <div className="mt-2 font-display text-6xl font-extrabold leading-none animate-countpop">{fmt(stats?.scans_month)}</div>
        {mom != null && (
          <div className="mt-3 inline-flex items-center gap-1.5 self-start rounded-full bg-white/15 px-3 py-1 text-[12px] font-semibold">
            {momUp ? <TrendingUp size={14} className="text-emerald-300" /> : <TrendingDown size={14} className="text-rose-300" />}
            <span className={momUp ? "text-emerald-300" : "text-rose-300"}>{momUp ? "+" : ""}{mom.toFixed(1)}%</span>
            <span className="opacity-75 font-normal">vs last month</span>
          </div>
        )}
        <div className="flex-1 flex flex-col justify-end">
          <div className="text-[10px] uppercase tracking-widest opacity-65 mb-1">Month to date vs prior month · target</div>
          <CompactComparison data={comparison} />
        </div>
      </div>

      {/* TOP 10 LOCATIONS — no scroll */}
      <div
        className="rounded-2xl p-6 text-white shadow-xl animate-rise overflow-hidden flex flex-col min-h-[330px] border border-white/10"
        style={{ background: "linear-gradient(150deg,#0d9488,#15803d)", animationDelay: "140ms" }}
        data-testid="stat-most-active-location"
      >
        <div className="flex items-center gap-2 text-[12px] font-semibold tracking-[0.18em] uppercase opacity-90 mb-2">
          <MapPin size={14} /> Most Active Locations · Top 10
        </div>
        <div className="flex-1 flex flex-col justify-between">
          {(stats?.most_active_locations || []).slice(0, 10).map((l, i) => {
            const active = activeLocationId === l.id;
            return (
              <button
                key={i}
                data-testid={`most-active-loc-${i}`}
                onClick={() => onLocationClick?.(l)}
                title={`View scans for ${l.name}`}
                className={`w-full flex items-center justify-between text-[12.5px] rounded-md px-2 py-[3px] transition-colors text-left
                  ${active ? "bg-white/25" : "hover:bg-white/12"}`}
              >
                <span className="flex items-center gap-2 truncate pr-2">
                  <span className="font-display font-bold opacity-60 w-4 shrink-0 text-right">{i + 1}</span>
                  <span className="truncate">{l.name}</span>
                </span>
                <span className="flex items-center gap-1.5 shrink-0">
                  {l.is_new ? (
                    <span className="text-[9px] font-bold bg-white/25 rounded px-1 py-px">NEW</span>
                  ) : l.mom_pct != null && (
                    <span className={`inline-flex items-center gap-0.5 text-[10px] font-bold ${l.mom_pct >= 0 ? "text-emerald-200" : "text-rose-200"}`}>
                      {l.mom_pct >= 0 ? <TrendingUp size={10} /> : <TrendingDown size={10} />}{l.mom_pct >= 0 ? "+" : ""}{l.mom_pct}%
                    </span>
                  )}
                  <span className="font-display font-bold tabular-nums">{l.total}</span>
                </span>
              </button>
            );
          })}
          {!loading && (stats?.most_active_locations || []).length === 0 && (
            <div className="text-[13px] opacity-70 text-center py-6 my-auto">No scans in range</div>
          )}
        </div>
      </div>
    </div>
  );
}
