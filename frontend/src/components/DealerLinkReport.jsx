import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { Handshake, Lock, Unlock, Settings2, ChevronDown, ChevronUp, Plus, Pencil, Trash2, X, FileText } from "lucide-react";

const usd0 = (n) => "$" + (n ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
const usd2 = (n) => "$" + (n ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const pct = (n) => `${((n ?? 0) * 100).toFixed(2)}%`;

const inputCls =
  "w-full rounded-lg bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2 outline-none focus:border-[#4f8dfd] placeholder:text-slate-500";

/** Monthly DealersLink billing report — customer rows + summary footer + Lock Invoice. */
export function DealerLinkReport({ month, monthLabel }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [locking, setLocking] = useState(false);

  const load = useCallback(() => {
    if (!month) return;
    setLoading(true);
    api.get("/reseller/dealerlink/monthly", { params: { month } })
      .then((r) => setData(r.data))
      .catch(() => toast.error("Could not load DealersLink report"))
      .finally(() => setLoading(false));
  }, [month]);

  useEffect(() => { load(); }, [load]);

  const lock = () => {
    if (!window.confirm(`Lock DealersLink invoice for ${monthLabel || month}? Historical rates will be preserved for audit.`)) return;
    setLocking(true);
    api.post("/reseller/dealerlink/lock", { month })
      .then(() => { toast.success("Invoice locked"); load(); })
      .catch((e) => toast.error(e.response?.data?.detail || "Could not lock invoice"))
      .finally(() => setLocking(false));
  };

  const unlock = () => {
    if (!window.confirm("Unlock this month's DealersLink invoice? Revenue will be recalculated on the next load.")) return;
    setLocking(true);
    api.delete(`/reseller/dealerlink/lock/${month}`)
      .then(() => { toast.success("Invoice unlocked"); load(); })
      .catch((e) => toast.error(e.response?.data?.detail || "Could not unlock"))
      .finally(() => setLocking(false));
  };

  const downloadPdf = async () => {
    try {
      const r = await api.get(`/reseller/dealerlink/pdf`, { params: { month }, responseType: "blob" });
      const url = window.URL.createObjectURL(new Blob([r.data], { type: "application/pdf" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `dealerslink_monthly_invoice_${month}.pdf`;
      document.body.appendChild(a); a.click(); a.remove();
      window.URL.revokeObjectURL(url);
    } catch (_e) {
      toast.error("Could not generate PDF");
    }
  };

  const summary = data?.summary || {};
  const rows = data?.rows || [];
  const locked = !!data?.locked;

  return (
    <div className="rounded-2xl glass border border-[#25304a] overflow-hidden" data-testid="dealerlink-report">
      <div className="px-5 py-4 border-b border-white/10 flex flex-wrap items-center justify-between gap-3">
        <div className="flex items-center gap-2.5">
          <span className="rounded-lg p-2" style={{ background: "linear-gradient(135deg,#7c3aed,#c026d3)" }}>
            <Handshake size={18} className="text-white" />
          </span>
          <div>
            <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm">DEALERSLINK MONTHLY BILLING REPORT</h3>
            <p className="text-xs text-slate-400 mt-0.5">
              {monthLabel || month} · {rows.length} customer{rows.length === 1 ? "" : "s"} · {summary.commission_structure || `commission tier ${summary.tier_label || "—"}`}
              {locked && <span className="ml-2 inline-flex items-center gap-1 rounded-full bg-emerald-500/15 border border-emerald-400/30 text-emerald-300 text-[10px] font-semibold px-2 py-0.5 uppercase tracking-wider">
                <Lock size={11} /> Locked · {(data?.locked_at || "").slice(0, 10)}
              </span>}
            </p>
          </div>
        </div>
        <div className="flex gap-2">
          <button data-testid="dl-pdf-btn" onClick={downloadPdf}
            className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-bold text-white shadow border border-white/10 bg-white/5 hover:bg-white/10">
            <FileText size={15} /> PDF
          </button>
          {locked ? (
            <button data-testid="dl-unlock-btn" onClick={unlock} disabled={locking}
              className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-bold text-white shadow border border-white/10 bg-white/5 hover:bg-white/10 disabled:opacity-40">
              <Unlock size={15} /> Unlock
            </button>
          ) : (
            <button data-testid="dl-lock-btn" onClick={lock} disabled={locking || rows.length === 0}
              className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-bold text-white shadow-lg disabled:opacity-40"
              style={{ background: "linear-gradient(135deg,#059669,#0d9488)" }}>
              <Lock size={15} /> {locking ? "Locking…" : "Lock Invoice"}
            </button>
          )}
        </div>
      </div>

      {/* Commission recap panel — standard vs FIXED_PACKAGE breakdown */}
      {!loading && rows.length > 0 && (
        <div className="px-5 py-4 border-b border-white/10 bg-[#0d1322]/60" data-testid="dl-recap">
          <div className="grid grid-cols-1 md:grid-cols-4 gap-3 text-xs">
            <div className="rounded-xl border border-white/10 bg-white/[0.02] p-3">
              <div className="text-[10px] uppercase tracking-widest text-slate-400 mb-1">Active Customers</div>
              <div className="font-display font-extrabold text-white text-xl tabular-nums" data-testid="recap-customers">{summary.total_customers ?? 0}</div>
              <div className="text-[10px] text-slate-400 mt-1">
                {summary.standard_customers ?? 0} std · {summary.fixed_package_customers ?? 0} fixed
              </div>
            </div>
            <div className="rounded-xl border border-cyan-400/25 bg-cyan-500/[0.06] p-3">
              <div className="text-[10px] uppercase tracking-widest text-cyan-300 mb-1">Total Account Equivalents</div>
              <div className="font-display font-extrabold text-cyan-200 text-xl tabular-nums" data-testid="recap-total-ae">{(summary.account_equivalents ?? 0).toFixed(2)}</div>
              <div className="text-[10px] text-slate-400 mt-1">
                Std {(summary.standard_account_equivalents ?? 0).toFixed(2)} · Fixed {(summary.fixed_package_account_equivalents ?? 0).toFixed(2)}
              </div>
            </div>
            <div className="rounded-xl border border-violet-400/25 bg-violet-500/[0.06] p-3">
              <div className="text-[10px] uppercase tracking-widest text-violet-300 mb-1">Commission Structure</div>
              <div className="font-display font-extrabold text-violet-200 text-lg tabular-nums" data-testid="recap-tier">
                {summary.commission_structure || `${Math.round((summary.tier_rate ?? 0) * 100)}%`}
              </div>
              <div className="text-[10px] text-slate-400 mt-1">
                Effective blended {((summary.blended_rate ?? 0) * 100).toFixed(2)}% <span className="opacity-70">· informational only</span>
              </div>
            </div>
            <div className="rounded-xl border border-emerald-400/25 bg-emerald-500/[0.06] p-3" data-testid="recap-invoice-total">
              <div className="text-[10px] uppercase tracking-widest text-emerald-300 mb-1">Historical Invoice Total</div>
              <div className="font-display font-extrabold text-emerald-200 text-xl tabular-nums" data-testid="recap-invoice-amount">{usd0(summary.invoice_total ?? summary.gross_revenue)}</div>
              <div className="text-[10px] text-slate-400 mt-1">
                {summary.invoice_number ? `${summary.invoice_number} · ` : ""}
                Billed to DealersLink · no commission
              </div>
            </div>
          </div>

          {/* Reconciliation banner */}
          {summary.reconciliation && (
            <div className={`mt-3 rounded-xl border p-3 ${summary.reconciliation.status === "VARIANCE" ? "border-amber-400/40 bg-amber-500/[0.08]" : "border-emerald-400/20 bg-emerald-500/[0.04]"}`}
              data-testid="recon-banner">
              <div className="flex items-baseline justify-between gap-2">
                <div className="text-[10px] uppercase tracking-widest text-slate-300">
                  Reconciliation · {summary.reconciliation.status}
                </div>
                {summary.reconciliation.authoritative_total != null && (
                  <div className="text-[10px] text-slate-400">
                    Authoritative source: {summary.reconciliation.authoritative_invoice_number || "manual"}
                  </div>
                )}
              </div>
              <div className="grid grid-cols-2 md:grid-cols-4 gap-2 mt-1.5 text-[11px]">
                <div>
                  <div className="text-[9px] uppercase tracking-widest text-slate-500">Computed</div>
                  <div className="font-display font-bold text-slate-200 tabular-nums">{usd2(summary.reconciliation.computed_invoice_total)}</div>
                </div>
                <div>
                  <div className="text-[9px] uppercase tracking-widest text-slate-500">Package Rollup</div>
                  <div className="font-display font-bold text-slate-200 tabular-nums">{usd2(summary.reconciliation.package_summary_total)}</div>
                </div>
                <div>
                  <div className="text-[9px] uppercase tracking-widest text-slate-500">Authoritative</div>
                  <div className="font-display font-bold text-emerald-200 tabular-nums" data-testid="recon-authoritative">
                    {summary.reconciliation.authoritative_total != null ? usd2(summary.reconciliation.authoritative_total) : "—"}
                  </div>
                </div>
                <div>
                  <div className="text-[9px] uppercase tracking-widest text-slate-500">Variance</div>
                  <div className={`font-display font-bold tabular-nums ${(summary.reconciliation.variance ?? 0) === 0 ? "text-emerald-300" : "text-amber-300"}`}>
                    {summary.reconciliation.variance != null ? usd2(summary.reconciliation.variance) : "—"}
                  </div>
                </div>
              </div>
              {summary.reconciliation.note && (
                <p className="text-[10px] text-slate-500 mt-2">{summary.reconciliation.note}</p>
              )}
            </div>
          )}

          {/* Package Summary — matches the DealersLink invoice Order Summary */}
          {(summary.package_summary || []).length > 0 && (
            <div className="mt-3 rounded-xl border border-white/10 bg-[#141b2d] p-3" data-testid="pkg-summary">
              <div className="text-[10px] uppercase tracking-widest text-slate-300 mb-2">Order Summary · by package</div>
              <table className="w-full text-[11px]">
                <thead className="text-slate-500 uppercase tracking-widest text-[9px]">
                  <tr><th className="text-left py-1">Package</th><th className="text-right">Qty</th><th className="text-right">Amount</th></tr>
                </thead>
                <tbody>
                  {summary.package_summary.map((p, i) => (
                    <tr key={i} className="border-t border-white/5" data-testid={`pkg-row-${i}`}>
                      <td className="py-1 text-slate-200">{p.package}</td>
                      <td className="text-right text-slate-300 tabular-nums">{p.quantity}</td>
                      <td className="text-right text-white font-display font-bold tabular-nums">{usd2(p.amount)}</td>
                    </tr>
                  ))}
                  <tr className="border-t-2 border-white/20">
                    <td className="py-1.5 font-bold text-white uppercase text-[10px] tracking-widest">Total</td>
                    <td className="text-right text-slate-400 tabular-nums">{summary.package_summary.reduce((a, p) => a + p.quantity, 0)}</td>
                    <td className="text-right text-emerald-200 font-display font-extrabold tabular-nums">{usd2(summary.reconciliation?.package_summary_total ?? 0)}</td>
                  </tr>
                </tbody>
              </table>
            </div>
          )}

          {/* Progressive slab breakdown */}
          {(summary.commission_slabs || []).length > 0 && (
            <div className="mt-3 rounded-xl border border-violet-400/20 bg-[#141b2d] p-3" data-testid="recap-slabs">
              <div className="text-[10px] uppercase tracking-widest text-violet-300 mb-2">Progressive Commission Slabs · applied to standard gross</div>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-2 text-[11px]">
                {summary.commission_slabs.map((slab, i) => (
                  <div key={i} className="rounded-lg border border-white/10 bg-white/[0.02] p-2.5" data-testid={`slab-${i}`}>
                    <div className="flex items-baseline justify-between mb-0.5">
                      <div className="text-slate-400 uppercase tracking-widest text-[9px]">
                        AE {slab.min_ae}{slab.max_ae ? `–${slab.max_ae}` : "+"}
                      </div>
                      <div className="font-display font-bold text-violet-200 tabular-nums">{Math.round((slab.rate ?? 0) * 100)}%</div>
                    </div>
                    <div className="text-white font-display font-bold text-base tabular-nums">
                      {(slab.ae ?? 0).toFixed(2)} <span className="text-slate-500 text-[10px] font-normal">AE</span>
                    </div>
                    <div className="flex items-baseline justify-between text-[10px] mt-1">
                      <span className="text-slate-500">Rev share {usd0(slab.revenue_share)}</span>
                      <span className="text-rose-300 tabular-nums">− {usd0(slab.commission)}</span>
                    </div>
                  </div>
                ))}
              </div>
            </div>
          )}

          {/* Internal Commission Analytics — subordinate section (informational) */}
          <div className="mt-3 rounded-xl border border-white/10 bg-[#0a0e1a] p-3" data-testid="commission-analytics">
            <div className="text-[10px] uppercase tracking-widest text-slate-400 mb-2">
              Internal Commission Analytics · <span className="opacity-70">not included in invoice total</span>
            </div>
            <div className="grid grid-cols-2 md:grid-cols-5 gap-2 text-[11px]">
              <div className="rounded-lg border border-white/10 bg-[#141b2d] p-2.5">
                <div className="text-slate-400 uppercase tracking-widest text-[9px]">Standard Gross</div>
                <div className="text-white font-display font-bold tabular-nums" data-testid="recap-standard-gross">{usd2(summary.standard_gross_revenue)}</div>
              </div>
              <div className="rounded-lg border border-white/10 bg-[#141b2d] p-2.5">
                <div className="text-slate-400 uppercase tracking-widest text-[9px]">DL Commission</div>
                <div className="text-rose-300 font-display font-bold tabular-nums" data-testid="recap-commission">− {usd2(summary.commission_dollars)}</div>
              </div>
              <div className="rounded-lg border border-white/10 bg-[#141b2d] p-2.5">
                <div className="text-slate-400 uppercase tracking-widest text-[9px]">Standard Net CarDr</div>
                <div className="text-emerald-300 font-display font-bold tabular-nums" data-testid="recap-standard-net">{usd2(summary.standard_net_cardr_revenue)}</div>
              </div>
              <div className="rounded-lg border border-white/10 bg-violet-500/[0.06] p-2.5">
                <div className="text-violet-300 uppercase tracking-widest text-[9px]">Fixed Package Rev</div>
                <div className="text-violet-200 font-display font-bold tabular-nums" data-testid="recap-fixed-rev">{usd2(summary.fixed_package_revenue)}</div>
              </div>
              <div className="rounded-lg border border-emerald-400/40 bg-emerald-500/[0.10] p-2.5">
                <div className="text-emerald-300 uppercase tracking-widest text-[9px]">Net Revenue to CarDr</div>
                <div className="text-emerald-200 font-display font-extrabold tabular-nums" data-testid="recap-total-due">{usd2(summary.net_cardr_revenue ?? summary.amount_due_cardr)}</div>
              </div>
            </div>
            <p className="text-[10px] text-slate-500 mt-2">
              Commission analytics are informational only and do <b>not</b> affect the historical invoice total above. The invoice billed to DealersLink is the sum of customer billing amounts (no commission deducted).
            </p>
          </div>
          <p className="text-[10px] text-slate-500 mt-2">FIXED_PACKAGE accounts count toward the tier volume, but their fixed revenue is excluded from the % commission calculation.</p>

          {/* Progressive Commission Policy — prominent rule */}
          <div className="mt-3 rounded-xl border border-cyan-400/25 bg-[#0d1322] p-3" data-testid="dl-policy">
            <div className="text-[10px] uppercase tracking-widest text-cyan-300 mb-1.5">DealerLink Progressive Commission Policy</div>
            <div className="grid grid-cols-1 md:grid-cols-3 gap-2 text-[11px] text-slate-300">
              <div>• First <b className="text-white">20 AE</b> @ <b className="text-cyan-200">20%</b> commission</div>
              <div>• AE <b className="text-white">21–50</b> @ <b className="text-amber-200">25%</b> commission</div>
              <div>• AE <b className="text-white">51+</b> @ <b className="text-rose-200">30%</b> commission</div>
            </div>
            <div className="text-[10px] text-slate-500 mt-2">
              Commission is progressive — a graduated schedule. Crossing into a higher tier does not change the commission percentage on earlier AE.
              FIXED_PACKAGE accounts count toward the AE volume but receive no additional percentage commission.
            </div>
          </div>
        </div>
      )}

      <div className="overflow-x-auto max-h-[560px] overflow-y-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-[#0d1322] text-slate-400 text-[11px] uppercase tracking-wider">
            <tr>
              <th className="text-left px-4 py-3">Customer</th>
              <th className="text-left px-3 py-3">Pricing Type</th>
              <th className="text-right px-3 py-3">Package Size</th>
              <th className="text-right px-3 py-3">Actual Scans</th>
              <th className="text-right px-3 py-3">Active Sub Scans</th>
              <th className="text-right px-3 py-3">100-Scan Equiv</th>
              <th className="text-right px-3 py-3">Gross</th>
              <th className="text-right px-3 py-3">Comm %</th>
              <th className="text-right px-3 py-3">Commission $</th>
              <th className="text-right px-3 py-3">Net CarDr Rev</th>
              <th className="text-right px-4 py-3">Amount Due</th>
              <th className="text-center px-2 py-3">Special</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={12} className="px-5 py-10 text-center text-slate-400">Loading…</td></tr>
            ) : rows.length === 0 ? (
              <tr><td colSpan={12} className="px-5 py-10 text-center text-slate-400" data-testid="dl-empty">
                No DealersLink customers active for {monthLabel || month}.
              </td></tr>
            ) : (() => {
              // Group rows by tier for progressive-tier grouping (0=FIXED, 1/2/3=std tiers).
              const groups = [];
              const groupBy = new Map();
              rows.forEach((r) => {
                const key = r.tier_index ?? 1;
                if (!groupBy.has(key)) {
                  groupBy.set(key, { tier: key, rows: [] });
                  groups.push(groupBy.get(key));
                }
                groupBy.get(key).rows.push(r);
              });
              // Ensure display order: FIXED (0), then Tier 1, 2, 3.
              groups.sort((a, b) => a.tier - b.tier);
              const groupHeader = (tier) => {
                if (tier === 0) return { label: "FIXED PACKAGE ACCOUNTS", sub: "Contractual · $0 commission · counts toward AE volume", tone: "violet" };
                const slab = (summary.commission_slabs || [])[tier - 1];
                if (!slab) return { label: `TIER ${tier}`, sub: "", tone: "slate" };
                const rng = slab.max_ae ? `AE ${slab.min_ae}–${slab.max_ae}` : `AE ${slab.min_ae}+`;
                return {
                  label: `TIER ${tier} · ${rng} · ${Math.round((slab.rate ?? 0) * 100)}%`,
                  sub: `${(slab.ae ?? 0).toFixed(2)} AE @ ${Math.round((slab.rate ?? 0) * 100)}% · commission ${usd0(slab.commission)}`,
                  tone: tier === 1 ? "cyan" : tier === 2 ? "amber" : "rose",
                };
              };
              const toneColor = { violet: "#7c3aed", cyan: "#0891b2", amber: "#d97706", rose: "#e11d48", slate: "#334155" };
              const out = [];
              groups.forEach((g, gi) => {
                const h = groupHeader(g.tier);
                out.push(
                  <tr key={`h-${g.tier}`} data-testid={`tier-header-${g.tier}`}>
                    <td colSpan={12} className="px-4 py-2 border-t-2 border-white/10 uppercase text-[11px] font-display font-bold tracking-widest text-white"
                      style={{ background: `linear-gradient(90deg, ${toneColor[h.tone]}55, transparent 60%)` }}>
                      <span className="text-white">{h.label}</span>
                      {h.sub && <span className="ml-3 text-[10px] text-slate-300 font-normal normal-case">· {h.sub}</span>}
                    </td>
                  </tr>
                );
                g.rows.forEach((r, i) => {
                  const isFixed = r.tier_index === 0;
                  const isSplit = r.is_split;
                  const rateColor = isFixed ? "text-violet-300" : isSplit ? "text-amber-300" : "text-slate-300";
                  out.push(
                    <tr key={r.customer_id ? `${r.customer_id}-${gi}-${i}` : `sp-${gi}-${i}`}
                      className={`border-t border-white/5 hover:bg-white/[0.03] ${isFixed ? "bg-violet-500/[0.05]" : ""}`}
                      data-testid={`dl-row-${r.customer_id ?? `${gi}-${i}`}`}>
                      <td className="px-4 py-2.5 text-slate-100 font-medium">{r.customer_name}</td>
                      <td className="px-3 py-2.5 text-slate-300 text-xs">{r.pricing_type}</td>
                      <td className="px-3 py-2.5 text-right text-slate-300 tabular-nums">{r.package_size?.toLocaleString() || "—"}</td>
                      <td className="px-3 py-2.5 text-right text-slate-300 tabular-nums">{r.actual_scans?.toLocaleString() ?? 0}</td>
                      <td className="px-3 py-2.5 text-right text-slate-300 tabular-nums">{r.active_sub_scans?.toLocaleString() ?? 0}</td>
                      <td className="px-3 py-2.5 text-right text-cyan-300 tabular-nums">
                        {(r.account_equivalent ?? 0).toFixed(2)}
                        {isSplit && <span className="ml-1 text-[9px] text-amber-300">*</span>}
                      </td>
                      <td className="px-3 py-2.5 text-right text-white font-display font-bold tabular-nums">{usd2(r.gross_revenue)}</td>
                      <td className={`px-3 py-2.5 text-right tabular-nums font-semibold ${rateColor}`} data-testid={`dl-row-rate-${r.customer_id ?? i}`}>
                        {r.commission_label ?? `${Math.round((r.commission_rate ?? 0) * 100)}%`}
                      </td>
                      <td className="px-3 py-2.5 text-right text-rose-300 tabular-nums">{usd2(r.commission_dollars)}</td>
                      <td className="px-3 py-2.5 text-right text-emerald-300 font-display font-bold tabular-nums">{usd2(r.net_cardr_revenue)}</td>
                      <td className="px-4 py-2.5 text-right text-white font-display font-bold tabular-nums">{usd2(r.amount_due_cardr)}</td>
                      <td className="px-2 py-2.5 text-center">
                        {isFixed && <span className="inline-flex rounded-full bg-violet-500/15 border border-violet-400/40 text-violet-300 text-[10px] font-semibold px-1.5 py-0.5">FIXED</span>}
                        {isSplit && <span className="inline-flex rounded-full bg-amber-500/15 border border-amber-400/40 text-amber-300 text-[10px] font-semibold px-1.5 py-0.5">SPLIT</span>}
                      </td>
                    </tr>
                  );
                });
              });
              return out;
            })()}
          </tbody>
          {rows.length > 0 && (
            <tfoot className="sticky bottom-0 bg-[#0d1322] border-t-2 border-white/20" data-testid="dl-summary-footer">
              <tr className="text-slate-300">
                <td colSpan={4} className="px-4 py-3 font-display font-bold text-slate-100 uppercase text-[11px] tracking-widest">Total Active DealersLink Customers</td>
                <td colSpan={2} className="px-3 py-3 text-right font-display text-xl font-extrabold text-white tabular-nums" data-testid="dl-total-customers">
                  {summary.total_customers}<span className="text-xs text-slate-400 font-normal ml-2">({summary.account_equivalents?.toFixed(2)} eq. 100-scan accts)</span>
                </td>
                <td className="px-3 py-3 text-right text-white font-display font-bold tabular-nums" data-testid="dl-total-gross">{usd2(summary.gross_revenue)}</td>
                <td className="px-3 py-3 text-right text-slate-400 tabular-nums" title={`Blended ${((summary.blended_rate ?? 0) * 100).toFixed(2)}%`}>{summary.commission_structure ? "PROG." : `${Math.round((summary.tier_rate ?? 0) * 100)}%`}</td>
                <td className="px-3 py-3 text-right text-rose-300 font-display font-bold tabular-nums" data-testid="dl-total-commission">− {usd2(summary.commission_dollars)}</td>
                <td className="px-3 py-3 text-right text-emerald-300 font-display font-bold tabular-nums" data-testid="dl-total-net">{usd2(summary.net_cardr_revenue)}</td>
                <td colSpan={2} className="px-4 py-3 text-right text-emerald-200 font-display text-lg font-extrabold tabular-nums" data-testid="dl-invoice-amount">{usd2(summary.amount_due_cardr)}</td>
              </tr>
            </tfoot>
          )}
        </table>
      </div>
    </div>
  );
}


/** Reseller settings: edit commission tiers + special account pricing (collapsible). */
export function ResellerSettings({ onChange }) {
  const [open, setOpen] = useState(false);
  const [tiers, setTiers] = useState([]);
  const [specials, setSpecials] = useState([]);
  const [savingTiers, setSavingTiers] = useState(false);
  const [modalOpen, setModalOpen] = useState(false);
  const [editing, setEditing] = useState(null);

  const load = useCallback(() => {
    api.get("/reseller/commissions").then((r) => setTiers(r.data.tiers || []));
    api.get("/reseller/special-accounts").then((r) => setSpecials(r.data.items || []));
  }, []);
  useEffect(() => { load(); }, [load]);

  const setTierField = (idx, field, val) => {
    setTiers((t) => t.map((row, i) => i === idx ? { ...row, [field]: val } : row));
  };
  const addTier = () => setTiers((t) => [...t, { min_accounts: 0, max_accounts: null, rate: 0.20 }]);
  const removeTier = (idx) => setTiers((t) => t.filter((_, i) => i !== idx));
  const saveTiers = () => {
    const clean = tiers.map((t) => ({
      min_accounts: Number(t.min_accounts) || 0,
      max_accounts: t.max_accounts === "" || t.max_accounts == null ? null : Number(t.max_accounts),
      rate: Number(t.rate) || 0,
    }));
    setSavingTiers(true);
    api.put("/reseller/commissions", { tiers: clean })
      .then(() => { toast.success("Commission tiers saved"); onChange?.(); })
      .catch(() => toast.error("Could not save tiers"))
      .finally(() => setSavingTiers(false));
  };

  const deleteSpecial = (s) => {
    if (!window.confirm(`Delete special account "${s.customer_name}"?`)) return;
    api.delete(`/reseller/special-accounts/${s.id}`)
      .then(() => { toast.success("Special account deleted"); load(); onChange?.(); })
      .catch(() => toast.error("Could not delete"));
  };

  return (
    <div className="rounded-2xl glass border border-[#25304a]" data-testid="reseller-settings">
      <button
        data-testid="reseller-settings-toggle"
        onClick={() => setOpen((o) => !o)}
        className="w-full px-5 py-4 flex items-center justify-between hover:bg-white/[0.02]"
      >
        <div className="flex items-center gap-2.5">
          <span className="rounded-lg p-2" style={{ background: "linear-gradient(135deg,#64748b,#334155)" }}>
            <Settings2 size={18} className="text-white" />
          </span>
          <div className="text-left">
            <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm">RESELLER SETTINGS</h3>
            <p className="text-xs text-slate-400 mt-0.5">DealersLink commission tiers · special account pricing · {specials.length} special{specials.length === 1 ? "" : "s"} configured</p>
          </div>
        </div>
        {open ? <ChevronUp size={20} className="text-slate-400" /> : <ChevronDown size={20} className="text-slate-400" />}
      </button>

      {open && (
        <div className="border-t border-white/10 p-5 space-y-6">
          {/* Commission tiers */}
          <div>
            <div className="flex items-center justify-between mb-3">
              <h4 className="font-display font-bold text-slate-200 text-xs uppercase tracking-widest">DealersLink Commission Tiers</h4>
              <div className="flex gap-2">
                <button data-testid="tier-add-btn" onClick={addTier} className="text-[11px] rounded-lg border border-white/10 px-2.5 py-1 text-slate-300 hover:bg-white/5">+ Add tier</button>
                <button data-testid="tier-save-btn" onClick={saveTiers} disabled={savingTiers} className="text-[11px] rounded-lg px-3 py-1 font-bold text-white shadow disabled:opacity-40"
                  style={{ background: "linear-gradient(135deg,#059669,#0d9488)" }}>{savingTiers ? "Saving…" : "Save Tiers"}</button>
              </div>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="text-slate-500 uppercase text-[10px] tracking-widest">
                  <tr>
                    <th className="text-left pb-2">Min Accounts</th>
                    <th className="text-left pb-2">Max Accounts (blank = ∞)</th>
                    <th className="text-left pb-2">Rate (0 – 1)</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {tiers.map((t, i) => (
                    <tr key={i} className="border-t border-white/5" data-testid={`tier-row-${i}`}>
                      <td className="py-2 pr-3">
                        <input type="number" min="0" className={inputCls}
                          value={t.min_accounts ?? ""} onChange={(e) => setTierField(i, "min_accounts", e.target.value)} />
                      </td>
                      <td className="py-2 pr-3">
                        <input type="number" min="0" className={inputCls}
                          value={t.max_accounts ?? ""} placeholder="∞"
                          onChange={(e) => setTierField(i, "max_accounts", e.target.value)} />
                      </td>
                      <td className="py-2 pr-3">
                        <input type="number" min="0" max="1" step="0.01" className={inputCls}
                          value={t.rate ?? ""} onChange={(e) => setTierField(i, "rate", e.target.value)} />
                        <span className="text-[10px] text-slate-500 ml-1">= {Math.round((Number(t.rate) || 0) * 100)}%</span>
                      </td>
                      <td className="py-2 text-right">
                        <button onClick={() => removeTier(i)} data-testid={`tier-remove-${i}`} className="text-rose-400 hover:text-rose-300 text-[11px]">Remove</button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>

          {/* Special account pricing */}
          <div>
            <div className="flex items-center justify-between mb-3">
              <h4 className="font-display font-bold text-slate-200 text-xs uppercase tracking-widest">Special Account Pricing</h4>
              <button data-testid="special-add-btn" onClick={() => { setEditing(null); setModalOpen(true); }}
                className="inline-flex items-center gap-1 text-[11px] rounded-lg px-2.5 py-1 font-bold text-white shadow"
                style={{ background: "linear-gradient(135deg,#7c3aed,#c026d3)" }}>
                <Plus size={12} /> Add Special
              </button>
            </div>
            <div className="overflow-x-auto">
              <table className="w-full text-xs">
                <thead className="text-slate-500 uppercase text-[10px] tracking-widest">
                  <tr>
                    <th className="text-left pb-2">Customer</th>
                    <th className="text-left pb-2">Customer ID</th>
                    <th className="text-left pb-2">Pricing Type</th>
                    <th className="text-right pb-2">Included Scans</th>
                    <th className="text-right pb-2">Price/Scan</th>
                    <th className="text-right pb-2">Fixed Price</th>
                    <th className="text-right pb-2">Fixed Acct Count</th>
                    <th className="text-right pb-2">Comm Override</th>
                    <th className="text-left pb-2">Effective</th>
                    <th className="text-left pb-2">Expires</th>
                    <th />
                  </tr>
                </thead>
                <tbody>
                  {specials.length === 0 ? (
                    <tr><td colSpan={11} className="py-4 text-center text-slate-500 text-[11px]">No special accounts configured.</td></tr>
                  ) : specials.map((s) => (
                    <tr key={s.id} className="border-t border-white/5" data-testid={`special-row-${s.id}`}>
                      <td className="py-2 pr-3 text-slate-100 font-medium">{s.customer_name}</td>
                      <td className="py-2 pr-3 text-slate-400">{s.customer_id ?? "—"}</td>
                      <td className="py-2 pr-3 text-slate-300">{s.pricing_type}</td>
                      <td className="py-2 pr-3 text-right text-slate-300 tabular-nums">{s.included_scans?.toLocaleString() ?? 0}</td>
                      <td className="py-2 pr-3 text-right text-slate-300 tabular-nums">{s.price_per_scan ? usd2(s.price_per_scan) : "—"}</td>
                      <td className="py-2 pr-3 text-right text-slate-300 tabular-nums">{s.fixed_package_price ? usd0(s.fixed_package_price) : "—"}</td>
                      <td className="py-2 pr-3 text-right text-cyan-300 tabular-nums font-display font-bold">{s.fixed_account_count != null ? Number(s.fixed_account_count).toFixed(2) : "—"}</td>
                      <td className="py-2 pr-3 text-right text-slate-300 tabular-nums">{s.commission_override != null ? pct(s.commission_override) : "—"}</td>
                      <td className="py-2 pr-3 text-slate-400">{s.effective_date || "—"}</td>
                      <td className="py-2 pr-3 text-slate-400">{s.expiration_date || "—"}</td>
                      <td className="py-2 text-right space-x-1">
                        <button data-testid={`special-edit-${s.id}`} onClick={() => { setEditing(s); setModalOpen(true); }} className="text-slate-400 hover:text-violet-300"><Pencil size={13} /></button>
                        <button data-testid={`special-delete-${s.id}`} onClick={() => deleteSpecial(s)} className="text-slate-400 hover:text-rose-400"><Trash2 size={13} /></button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        </div>
      )}

      {modalOpen && (
        <SpecialAccountModal
          initial={editing}
          onClose={() => { setModalOpen(false); setEditing(null); }}
          onSaved={() => { setModalOpen(false); setEditing(null); load(); onChange?.(); }}
        />
      )}
    </div>
  );
}

function SpecialAccountModal({ initial, onClose, onSaved }) {
  const [f, setF] = useState({
    customer_id: initial?.customer_id ?? "",
    customer_name: initial?.customer_name ?? "",
    pricing_type: initial?.pricing_type ?? "SPECIAL_PER_SCAN",
    included_scans: initial?.included_scans ?? 0,
    price_per_scan: initial?.price_per_scan ?? 0,
    fixed_package_price: initial?.fixed_package_price ?? 0,
    fixed_account_count: initial?.fixed_account_count ?? "",
    commission_override: initial?.commission_override ?? "",
    effective_date: initial?.effective_date ?? "",
    expiration_date: initial?.expiration_date ?? "",
    active: initial?.active ?? true,
    notes: initial?.notes ?? "",
  });
  const [saving, setSaving] = useState(false);
  const set = (k, v) => setF((s) => ({ ...s, [k]: v }));

  const submit = () => {
    if (!f.customer_name) { toast.error("Customer name is required"); return; }
    const body = {
      customer_id: f.customer_id === "" ? null : Number(f.customer_id),
      customer_name: f.customer_name,
      reseller_id: "dealerlink",
      pricing_type: f.pricing_type,
      included_scans: Number(f.included_scans) || 0,
      price_per_scan: Number(f.price_per_scan) || 0,
      fixed_package_price: Number(f.fixed_package_price) || 0,
      fixed_account_count: f.fixed_account_count === "" ? null : Number(f.fixed_account_count),
      commission_override: f.commission_override === "" ? null : Number(f.commission_override),
      effective_date: f.effective_date || null,
      expiration_date: f.expiration_date || null,
      active: !!f.active,
      notes: f.notes || "",
    };
    setSaving(true);
    const req = initial
      ? api.put(`/reseller/special-accounts/${initial.id}`, body)
      : api.post("/reseller/special-accounts", body);
    req.then(() => { toast.success(initial ? "Updated" : "Added"); onSaved(); })
      .catch((e) => toast.error(e.response?.data?.detail || "Could not save"))
      .finally(() => setSaving(false));
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm" data-testid="special-modal">
      <div className="w-full max-w-2xl rounded-2xl bg-[#0d1322] border border-[#25304a] shadow-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-white/10 flex items-center justify-between">
          <h3 className="font-display font-bold text-slate-100">{initial ? "Edit Special Account" : "Add Special Account"}</h3>
          <button data-testid="special-modal-close" onClick={onClose} className="text-slate-400 hover:text-slate-200"><X size={20} /></button>
        </div>
        <div className="p-5 space-y-4 max-h-[70vh] overflow-y-auto">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Customer Name *</label>
              <input data-testid="special-name" className={inputCls} value={f.customer_name} onChange={(e) => set("customer_name", e.target.value)} />
            </div>
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Customer ID (location.id — optional)</label>
              <input data-testid="special-cid" type="number" className={inputCls} value={f.customer_id ?? ""} onChange={(e) => set("customer_id", e.target.value)} />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Pricing Type</label>
              <select data-testid="special-ptype" className={inputCls} value={f.pricing_type} onChange={(e) => set("pricing_type", e.target.value)}>
                <option value="SPECIAL_PER_SCAN">SPECIAL_PER_SCAN</option>
                <option value="FIXED_PACKAGE">FIXED_PACKAGE</option>
                <option value="PER_SCAN_UNCAPPED">PER_SCAN_UNCAPPED</option>
              </select>
            </div>
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Included / Contracted Scans</label>
              <input data-testid="special-included" type="number" min="0" className={inputCls} value={f.included_scans} onChange={(e) => set("included_scans", e.target.value)} />
            </div>
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Price per Scan ($)</label>
              <input data-testid="special-pps" type="number" min="0" step="0.01" className={inputCls} value={f.price_per_scan} onChange={(e) => set("price_per_scan", e.target.value)} />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Fixed Package Price ($ — for FIXED_PACKAGE)</label>
              <input data-testid="special-fixed" type="number" min="0" step="0.01" className={inputCls} value={f.fixed_package_price} onChange={(e) => set("fixed_package_price", e.target.value)} />
            </div>
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Fixed Account Count (overrides scans÷100)</label>
              <input data-testid="special-fac" type="number" min="0" step="0.01" className={inputCls}
                value={f.fixed_account_count ?? ""}
                onChange={(e) => set("fixed_account_count", e.target.value)}
                placeholder="e.g. 3.00 · leave blank to derive from scans" />
            </div>
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Commission Override (0-1, blank = use tier)</label>
            <input data-testid="special-comm" type="number" min="0" max="1" step="0.01" className={inputCls} value={f.commission_override ?? ""} onChange={(e) => set("commission_override", e.target.value)} placeholder="e.g. 0.25" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Effective Date</label>
              <input data-testid="special-effective" type="date" className={inputCls} value={f.effective_date || ""} onChange={(e) => set("effective_date", e.target.value)} />
            </div>
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Expiration Date</label>
              <input data-testid="special-expiration" type="date" className={inputCls} value={f.expiration_date || ""} onChange={(e) => set("expiration_date", e.target.value)} />
            </div>
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Notes</label>
            <textarea data-testid="special-notes" rows={2} className={inputCls} value={f.notes} onChange={(e) => set("notes", e.target.value)} />
          </div>
          <label className="inline-flex items-center gap-2 text-sm text-slate-300">
            <input data-testid="special-active" type="checkbox" checked={f.active} onChange={(e) => set("active", e.target.checked)} />
            Active
          </label>
        </div>
        <div className="px-5 py-4 border-t border-white/10 flex justify-end gap-3">
          <button data-testid="special-cancel" onClick={onClose} className="rounded-xl px-4 py-2.5 text-sm font-semibold text-slate-300 hover:text-white border border-[#2c3850] hover:border-[#3a4a6a]">Cancel</button>
          <button data-testid="special-save" onClick={submit} disabled={saving}
            className="rounded-xl px-5 py-2.5 text-sm font-bold text-white shadow-lg disabled:opacity-40"
            style={{ background: "linear-gradient(135deg,#7c3aed,#c026d3)" }}>
            {saving ? "Saving…" : initial ? "Save Changes" : "Add Special"}
          </button>
        </div>
      </div>
    </div>
  );
}
