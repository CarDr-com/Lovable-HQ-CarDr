import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { DbStatusBadge } from "@/components/DbStatusBadge";
import { RevenueByPlanDonut, RevenueBar } from "@/components/RevenueCharts";
import { RevenueTrend } from "@/components/RevenueTrend";
import { RevenueReceivedBar } from "@/components/RevenueReceivedBar";
import { DollarSign, MapPin, Gauge, CircleDollarSign, TrendingUp, TrendingDown, Eraser } from "lucide-react";
import { SearchableSelect } from "@/components/SearchableSelect";
import { DealerLinkReport, ResellerSettings } from "@/components/DealerLinkReport";

const usd0 = (n) => "$" + (n ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
const usd2 = (n) => "$" + (n ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const round2 = (n) => Math.round((n + Number.EPSILON) * 100) / 100;
const fmtMonth = (m) => {
  const [y, mo] = (m || "").split("-");
  return mo ? new Date(Number(y), Number(mo) - 1, 1).toLocaleString("en-US", { month: "short", year: "numeric" }) : (m || "—");
};

const selectCls =
  "rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2.5 outline-none focus:border-[#4f8dfd] cursor-pointer appearance-none min-w-[170px]";
const selectStyle = {
  backgroundImage: "url(\"data:image/svg+xml;charset=UTF-8,%3csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%238a99b5' stroke-width='2'%3e%3cpath d='M6 9l6 6 6-6'/%3e%3c/svg%3e\")",
  backgroundRepeat: "no-repeat", backgroundPosition: "right 0.6rem center", backgroundSize: "1rem",
};


function HeroCard({ icon: Icon, label, value, sub, gradient, delay, testid, badge, children }) {
  return (
    <div
      className="rounded-2xl p-6 text-white shadow-xl animate-rise relative overflow-hidden min-h-[210px] flex flex-col border border-white/10"
      style={{ background: gradient, animationDelay: delay }}
      data-testid={testid}
    >
      <Icon size={92} className="absolute -right-4 -top-4 opacity-[0.12]" strokeWidth={1.3} />
      <div className="text-[12px] font-semibold tracking-[0.2em] uppercase opacity-85">{label}</div>
      <div className="mt-2 flex items-end gap-3 flex-wrap">
        <span className="font-display text-5xl font-extrabold leading-none animate-countpop">{value}</span>
        {badge}
      </div>
      <div className="text-[11px] uppercase tracking-widest opacity-65 mt-1.5">{sub}</div>
      <div className="flex-1 flex flex-col justify-end mt-4">{children}</div>
    </div>
  );
}

function MoMBadge({ pct, testid }) {
  if (pct == null) return null;
  const up = pct >= 0;
  return (
    <span
      data-testid={testid}
      className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-[13px] font-bold mb-0.5 ${up ? "bg-white/25" : "bg-black/30"}`}
    >
      {up ? <TrendingUp size={13} /> : <TrendingDown size={13} />}
      {up ? "+" : ""}{pct}%
    </span>
  );
}

function SplitBar({ recurring, metered }) {
  const t = recurring + metered || 1;
  const rPct = Math.round((recurring / t) * 100);
  return (
    <div>
      <div className="flex h-2.5 rounded-full overflow-hidden bg-white/15">
        <div style={{ width: `${rPct}%` }} className="bg-white/90" />
        <div style={{ width: `${100 - rPct}%` }} className="bg-white/40" />
      </div>
      <div className="flex justify-between mt-2 text-[11px]">
        <span className="opacity-85"><b className="font-display">{usd0(recurring)}</b> recurring ({rPct}%)</span>
        <span className="opacity-85"><b className="font-display">{usd0(metered)}</b> usage ({100 - rPct}%)</span>
      </div>
    </div>
  );
}

function MiniTile({ label, value, accent }) {
  return (
    <div className="rounded-lg bg-white/10 border border-white/15 px-2.5 py-1.5">
      <div className="text-[9px] uppercase tracking-widest opacity-70">{label}</div>
      <div className={`font-display font-bold text-[13px] mt-0.5 tabular-nums ${accent || ""}`}>{value}</div>
    </div>
  );
}

function MiniLegend({ title, rows }) {
  return (
    <div className="space-y-1">
      <div className="text-[10px] uppercase tracking-widest opacity-60 mb-1">{title}</div>
      {rows.length === 0 ? (
        <div className="text-[12px] opacity-60">—</div>
      ) : rows.map((r, i) => (
        <div key={i} className="flex items-center justify-between text-[12.5px]">
          <span className="truncate opacity-90 pr-2">{r.label}</span>
          <span className="font-display font-bold tabular-nums">{r.value}</span>
        </div>
      ))}
    </div>
  );
}

export default function Revenue() {
  const [opts, setOpts] = useState({ partners: [], locations: [], months: [] });
  const [month, setMonth] = useState("");
  const [partnerId, setPartnerId] = useState("");
  const [locationId, setLocationId] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    api.get("/dashboard/revenue/options").then((r) => setOpts(r.data)).catch(() => {});
  }, []);

  useEffect(() => {
    let alive = true;
    setLoading(true);
    const params = {};
    if (month) params.month = month;
    if (partnerId) params.partner_id = partnerId;
    if (locationId) params.location_id = locationId;
    api.get("/dashboard/revenue", { params })
      .then((r) => { if (alive) setData(r.data); })
      .catch(() => { if (alive) { setData(null); toast.error("Could not load revenue. Please retry."); } })
      .finally(() => { if (alive) setLoading(false); });
    return () => { alive = false; };
  }, [month, partnerId, locationId, refreshKey]);

  const activeMonth = month || opts.months?.[0]?.value || "";

  const handlePartnerChange = (val) => {
    setPartnerId(val);
    if (val && locationId) {
      const loc = opts.locations.find((l) => String(l.id) === String(locationId));
      if (loc && String(loc.partner_id) !== String(val)) setLocationId("");
    }
  };

  const locationOptions = useMemo(() => {
    const filtered = partnerId
      ? opts.locations.filter((l) => String(l.partner_id) === String(partnerId))
      : opts.locations;
    return [{ value: "", label: "All Locations" }, ...filtered.map((l) => ({ value: l.id, label: l.name }))];
  }, [opts.locations, partnerId]);

  const items = data?.items || [];
  const monthLabel = useMemo(() => data?.month_label || "Current Month", [data]);

  const updateOwner = (it, owner) => {
    const lid = it.location_id;
    const entity = typeof lid === "number" ? `loc:${lid}` : String(it.id);
    api.put("/sales/owner-assignment", { entity, sales_owner: owner })
      .then(() => setData((d) => ({
        ...d,
        items: d.items.map((x) => (x.id === it.id ? { ...x, sales_owner: owner } : x)),
      })))
      .catch(() => toast.error("Could not update owner."));
  };

  const { metered, recurring, topPartners, partnerCount, topLoc } = useMemo(() => {
    const byPartner = {};
    items.forEach((i) => {
      if (!byPartner[i.partner]) byPartner[i.partner] = new Set();
      byPartner[i.partner].add(i.location_id);
    });
    const tp = Object.entries(byPartner)
      .map(([name, set]) => ({ label: name, value: set.size }))
      .sort((a, b) => b.value - a.value)
      .slice(0, 3);
    return {
      metered: data?.usage_revenue || 0,
      recurring: data?.recurring_revenue || 0,
      topPartners: tp,
      partnerCount: Object.keys(byPartner).length,
      topLoc: items[0] || null,
    };
  }, [items, data]);

  return (
    <div className="p-6 lg:p-8 space-y-6 max-w-[1600px] mx-auto">
      <DbStatusBadge className="mb-1" />
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 border-b border-white/10 pb-5">
        <div className="flex items-center gap-3">
          <span className="rounded-xl p-2.5 shadow-lg" style={{ background: "linear-gradient(135deg,#10b981,#22d3ee)" }}>
            <CircleDollarSign size={22} className="text-white" />
          </span>
          <div>
            <h1 className="font-display text-2xl sm:text-3xl font-extrabold tracking-tight text-white leading-none">Revenue Analytics</h1>
            <p className="text-[11px] uppercase tracking-[0.22em] text-slate-400 mt-1.5">Active Subscriptions · {monthLabel}</p>
          </div>
        </div>
        <div className="flex flex-wrap gap-3">
          <select data-testid="revenue-month-select" className={selectCls} style={selectStyle} value={month} onChange={(e) => setMonth(e.target.value)}>
            {opts.months.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
          </select>
          <select data-testid="revenue-partner-select" className={selectCls} style={selectStyle} value={partnerId} onChange={(e) => handlePartnerChange(e.target.value)}>
            <option value="">All Partners</option>
            {opts.partners.map((p) => <option key={p.id} value={p.id}>{p.name} ({p.locations})</option>)}
          </select>
          <SearchableSelect
            testid="revenue-location-select"
            value={locationId}
            onChange={setLocationId}
            placeholder="All Locations"
            options={locationOptions}
          />
        </div>
      </div>

      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-5">
        <HeroCard
          testid="kpi-total-revenue" icon={DollarSign} label="Net Revenue to CarDr / Month"
          gradient="linear-gradient(150deg,#2563eb,#0891b2)"
          value={loading ? "…" : usd0(data?.net_cardr_revenue)}
          badge={!loading && <MoMBadge pct={data?.change_pct} testid="revenue-mom-badge" />}
          sub={loading ? "" : (data?.change_pct != null
            ? `vs ${data?.prev_month_label} · ${usd0(data?.prev_net_cardr_revenue ?? data?.prev_total_revenue)}`
            : `${monthLabel} · net of DealerLink commission`)}
        >
          <SplitBar recurring={recurring} metered={metered} />
          <div className="flex flex-wrap justify-between gap-x-3 gap-y-1 mt-2 pt-2 border-t border-white/15 text-[11px]" data-testid="hero-sub-adapter-split">
            <span className="opacity-85" data-testid="hero-code-clear-count">
              <b className="font-display">{(data?.code_clear_count ?? 0).toLocaleString()}</b> code clears · {usd0(data?.code_clear_revenue)}
            </span>
            {(data?.cold_scan_count ?? 0) > 0 && (
              <span className="opacity-85" data-testid="hero-cold-scan-count">
                <b className="font-display">{(data?.cold_scan_count ?? 0).toLocaleString()}</b> battery cold · {usd0(data?.cold_scan_revenue)}
              </span>
            )}
            <span className="opacity-85" data-testid="hero-hardware-revenue">
              <b className="font-display">{usd0(data?.hardware_revenue)}</b> hardware
            </span>
          </div>
          <div className="grid grid-cols-3 gap-1.5 mt-3">
            <MiniTile label="Projected" value={loading ? "…" : usd0(data?.projected_month_end)} />
            <MiniTile label="Target" value={data?.revenue_target ? usd0(data?.revenue_target) : "—"} />
            <MiniTile label="Gap" value={data?.revenue_target ? usd0(data?.gap_to_target) : "—"}
              accent={(data?.gap_to_target ?? 0) >= 0 ? "text-rose-200" : "text-emerald-200"} />
          </div>
        </HeroCard>

        <HeroCard
          testid="kpi-subscribed-locations" icon={MapPin} label="Subscribed Locations"
          gradient="linear-gradient(150deg,#7c3aed,#c026d3)" delay="70ms"
          value={loading ? "…" : (data?.subscribed_locations ?? 0).toLocaleString()}
          sub={`across ${partnerCount} partner${partnerCount === 1 ? "" : "s"}`}
        >
          <MiniLegend title="Top partners · locations" rows={topPartners} />
        </HeroCard>

        <HeroCard
          testid="kpi-arpl" icon={Gauge} label="Avg Revenue / Location"
          gradient="linear-gradient(150deg,#0d9488,#15803d)" delay="140ms"
          value={loading ? "…" : usd2(data?.arpl)}
          sub="ARPL = total ÷ locations"
        >
          <MiniLegend
            title="Top earning location"
            rows={topLoc ? [{ label: topLoc.location, value: usd0(topLoc.revenue) }] : []}
          />
        </HeroCard>

        <HeroCard
          testid="kpi-code-cleared" icon={Eraser} label="Code Cleared · Manheim"
          gradient="linear-gradient(150deg,#db2777,#f97316)" delay="210ms"
          value={loading ? "…" : (data?.code_clear_count ?? 0).toLocaleString()}
          sub={`${monthLabel} · $${(data?.code_clear_rate ?? 1.05).toFixed(2)} per clear`}
        >
          <div className="mt-auto">
            <div className="text-[10px] uppercase tracking-widest opacity-70">Code Clear Revenue</div>
            <div className="font-display text-3xl font-extrabold mt-0.5 tabular-nums" data-testid="code-clear-revenue">
              {loading ? "…" : usd2(data?.code_clear_revenue)}
            </div>
            <div className="text-[10px] opacity-70 mt-1">counted in Total Revenue</div>
          </div>
        </HeroCard>
      </div>

      <RevenueTrend partnerId={partnerId} locationId={locationId} />
      <RevenueReceivedBar months={12} />

      {/* Billing Model Breakdown (item 9) */}
      <div className="rounded-2xl glass border border-[#25304a] p-5" data-testid="billing-breakdown">
        <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm mb-4">BILLING MODEL BREAKDOWN</h3>
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-4 gap-4">
          {(data?.billing_breakdown || []).map((b, i) => {
            const pct = data?.total_revenue ? Math.round((b.value / data.total_revenue) * 100) : 0;
            const grad = ["linear-gradient(135deg,#2563eb,#0891b2)", "linear-gradient(135deg,#7c3aed,#c026d3)", "linear-gradient(135deg,#0d9488,#15803d)", "linear-gradient(135deg,#f59e0b,#ea580c)"][i];
            return (
              <div key={b.key} data-testid={`billing-tile-${b.key}`} className="rounded-xl p-4 text-white border border-white/10" style={{ background: grad }}>
                <div className="text-[11px] font-semibold uppercase tracking-widest opacity-85">{b.label}</div>
                <div className="text-[10px] uppercase tracking-wider opacity-60">{b.sublabel}</div>
                <div className="font-display text-3xl font-extrabold mt-2">{usd0(b.value)}</div>
                <div className="mt-2 h-1.5 rounded-full bg-white/20 overflow-hidden">
                  <div className="h-full rounded-full bg-white/85" style={{ width: `${pct}%` }} />
                </div>
                <div className="text-[10px] opacity-75 mt-1">{pct}% of total revenue</div>
              </div>
            );
          })}
        </div>
      </div>

      {/* Direct vs Indirect (item 10) + DealersLink reseller commission */}
      <div className="rounded-2xl glass border border-[#25304a] p-5" data-testid="direct-indirect">
        <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm mb-1">DIRECT vs. INDIRECT (DEALERSLINK) REVENUE</h3>
        <p className="text-xs text-slate-400 mb-4">Indirect = DealersLink resells to dealerships · Direct = sold &amp; billed by CarDr. Net values already deduct reseller commission.</p>
        {(() => {
          const dir = data?.direct_revenue || 0;
          const indGross = data?.indirect_gross_revenue || 0;
          const indNet = data?.indirect_revenue || 0;
          const commissionD = data?.dealerlink_commission_dollars || 0;
          const commissionRate = data?.dealerlink_commission_rate || 0;
          const ae = data?.dealerlink_account_equivalents || 0;
          const tierLabel = data?.dealerlink_tier_label || "—";
          const totalNet = dir + indNet || 1;
          const dPct = Math.round((dir / totalNet) * 100);
          return (
            <>
              <div className="grid grid-cols-1 sm:grid-cols-3 gap-4 mb-4">
                <div data-testid="direct-tile" className="rounded-xl bg-[#141b2d] border border-white/10 p-4">
                  <div className="text-[11px] uppercase tracking-widest text-cyan-300">Direct · CarDr</div>
                  <div className="font-display text-3xl font-extrabold text-white mt-1">{usd0(dir)}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5">{dPct}% of net revenue</div>
                </div>
                <div data-testid="indirect-gross-tile" className="rounded-xl bg-[#141b2d] border border-violet-400/20 p-4">
                  <div className="text-[11px] uppercase tracking-widest text-violet-300">Indirect · DealersLink Gross</div>
                  <div className="font-display text-3xl font-extrabold text-white mt-1">{usd0(indGross)}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5" data-testid="dl-ae-label">
                    {ae.toFixed(2)} 100-scan accts · Tier {tierLabel}
                  </div>
                </div>
                <div data-testid="indirect-net-tile" className="rounded-xl bg-[#141b2d] border border-emerald-400/30 p-4">
                  <div className="text-[11px] uppercase tracking-widest text-emerald-300">Indirect · Net (after commission)</div>
                  <div className="font-display text-3xl font-extrabold text-white mt-1">{usd0(indNet)}</div>
                  <div className="text-[11px] text-slate-400 mt-0.5" data-testid="dl-commission-label">
                    − {usd0(commissionD)} · {Math.round(commissionRate * 100)}% commission
                  </div>
                </div>
              </div>
              <div className="flex h-3 rounded-full overflow-hidden bg-white/10">
                <div style={{ width: `${dPct}%`, background: "#22d3ee" }} title="Direct" />
                <div style={{ width: `${100 - dPct}%`, background: "#a78bfa" }} title="Indirect (net)" />
              </div>
              <div className="flex justify-between text-[10px] text-slate-500 mt-1.5 uppercase tracking-widest">
                <span>Direct</span>
                <span>Indirect · net</span>
              </div>
            </>
          );
        })()}
      </div>

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <RevenueByPlanDonut data={data?.by_plan || []} />
        <RevenueBar data={data?.top_locations || []} title="TOP LOCATIONS BY REVENUE" />
      </div>

      <RevenueBar data={data?.by_partner || []} title="REVENUE BY PARTNER" />

      {/* DealersLink monthly billing report — reseller channel, net-of-commission summary. */}
      <DealerLinkReport month={activeMonth} monthLabel={monthLabel} />

      <div className="rounded-2xl glass border border-[#25304a] overflow-hidden" data-testid="revenue-table">
        <div className="px-5 py-4 border-b border-white/10 flex items-center justify-between">
          <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm">SUBSCRIPTION DETAILS</h3>
          <span className="text-xs text-slate-400">{items.length} subscriptions</span>
        </div>
        <div className="overflow-x-auto max-h-[560px] overflow-y-auto">
          <table className="w-full text-sm">
            <thead className="sticky top-0 bg-[#0d1322] text-slate-400 text-[11px] uppercase tracking-wider">
              <tr>
                <th className="text-left px-5 py-3">Location</th>
                <th className="text-left px-5 py-3">Partner</th>
                <th className="text-left px-5 py-3">Plan</th>
                <th className="text-left px-5 py-3">Status</th>
                <th className="text-left px-5 py-3">Billing Model</th>
                <th className="text-left px-5 py-3">Sales Owner</th>
                <th className="text-right px-5 py-3">Revenue (mo)</th>
                <th className="text-left px-5 py-3">Renews</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={8} className="px-5 py-10 text-center text-slate-400">Loading…</td></tr>
              ) : items.length === 0 ? (
                <tr><td colSpan={8} className="px-5 py-10 text-center text-slate-400">No subscriptions found</td></tr>
              ) : items.map((it) => (
                <tr key={it.id} className="border-t border-white/5 hover:bg-white/[0.03]" data-testid={`revenue-row-${it.id}`}>
                  <td className="px-5 py-3 text-slate-100 font-medium">{it.location}</td>
                  <td className="px-5 py-3 text-slate-400">{it.partner}</td>
                  <td className="px-5 py-3 text-slate-300">{it.plan}</td>
                  <td className="px-5 py-3">
                    <span className="rounded-full bg-emerald-500/15 border border-emerald-400/30 text-emerald-300 text-[11px] font-semibold px-2 py-0.5 capitalize">{it.status}</span>
                  </td>
                  <td className="px-5 py-3 text-slate-300 tabular-nums">
                    {it.billing_model}
                    {it.cycle && (
                      <span className="block text-[10px] text-amber-300/90 mt-0.5" data-testid={`revenue-cycle-${it.id}`}>
                        Cycle: {it.cycle}
                      </span>
                    )}
                  </td>
                  <td className="px-5 py-3">
                    <select data-testid={`revenue-owner-${it.id}`} value={it.sales_owner || ""}
                      onChange={(e) => updateOwner(it, e.target.value)}
                      className="rounded-lg bg-[#1a2236] border border-[#2c3850] text-xs text-slate-100 px-2 py-1 outline-none focus:border-[#4f8dfd]">
                      <option value="">—</option>
                      {(data?.owners || []).map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  </td>
                  <td className="px-5 py-3 text-right text-white font-display font-bold tabular-nums">
                    {usd2(it.revenue)}
                    {it.metered && it.scans > 0 && <span className="ml-1 text-[10px] text-cyan-300">({it.scans.toLocaleString()} scans × ${(it.revenue / it.scans).toFixed(2)})</span>}
                  </td>
                  <td className="px-5 py-3 text-slate-400">{it.renew_date || "—"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>


      {/* Reseller settings: commission tiers + special account pricing (collapsible). */}
      <ResellerSettings onChange={() => setRefreshKey((k) => k + 1)} />
    </div>
  );
}
