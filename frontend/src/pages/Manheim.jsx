import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { DbStatusBadge } from "@/components/DbStatusBadge";
import {
  BarChart, Bar, Cell, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Legend,
} from "recharts";
import { Gavel, CalendarClock, ScanLine, DollarSign, TrendingUp, TrendingDown, CircleCheckBig, ShieldAlert, FileText, MapPin, UserCircle, Wallet, Download, Loader2 } from "lucide-react";

const today = () => new Date().toLocaleDateString("en-CA");
// Prior calendar month range (1st through last day, ET local).
const priorMonthRange = () => {
  const now = new Date();
  const first = new Date(now.getFullYear(), now.getMonth() - 1, 1);
  const last = new Date(now.getFullYear(), now.getMonth(), 0); // day 0 of curr month = last day of prior
  return { from: first.toLocaleDateString("en-CA"), to: last.toLocaleDateString("en-CA") };
};
const num = (n) => (n ?? 0).toLocaleString();
const usd = (n) => "$" + (n ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
const usd2 = (n) => "$" + (n ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
const COLORS = ["#4f8dfd", "#22d3ee", "#9b6dff", "#34d399", "#fbbf24", "#fb7185", "#60a5fa", "#2dd4bf", "#c084fc", "#f59e0b"];
const inputCls = "rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2 outline-none focus:border-[#4f8dfd]";

function StatCard({ icon: Icon, label, value, sub, gradient, big, testid }) {
  return (
    <div className={`rounded-2xl p-6 text-white shadow-xl relative overflow-hidden border border-white/10 ${big ? "" : ""}`}
      style={{ background: gradient }} data-testid={testid}>
      <Icon size={84} className="absolute -right-3 -top-3 opacity-[0.12]" strokeWidth={1.3} />
      <div className="text-[11px] font-semibold tracking-[0.2em] uppercase opacity-85">{label}</div>
      <div className="mt-2 font-display text-4xl font-extrabold leading-none">{value}</div>
      {sub && <div className="text-[11px] uppercase tracking-widest opacity-65 mt-1.5">{sub}</div>}
    </div>
  );
}

function Panel({ title, icon: Icon, color, children, testid, right }) {
  return (
    <div className="rounded-2xl glass border border-[#25304a] p-5" data-testid={testid}>
      <div className="flex items-center justify-between mb-4">
        <div className="flex items-center gap-2">
          <Icon size={18} style={{ color }} />
          <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm">{title}</h3>
        </div>
        {right}
      </div>
      {children}
    </div>
  );
}

function ScanTooltip({ active, payload, label }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="rounded-lg bg-[#0d1322] border border-[#2c3850] px-3 py-2 shadow-xl">
      <div className="text-xs text-slate-400">{d.name || label}</div>
      {payload.map((p) => (
        <div key={p.dataKey} className="text-sm font-bold" style={{ color: p.color }}>
          {p.name}: {p.dataKey.includes("revenue") ? usd2(p.value) : num(p.value)}
        </div>
      ))}
    </div>
  );
}

export default function Manheim() {
  const _init = priorMonthRange();
  const [from, setFrom] = useState(_init.from);
  const [to, setTo] = useState(_init.to);
  const [draft, setDraft] = useState({ from: _init.from, to: _init.to });
  const [overview, setOverview] = useState(null);
  const [mtd, setMtd] = useState(null);
  const [loading, setLoading] = useState(true);
  const [owners, setOwners] = useState([]);
  const [owner, setOwner] = useState("");
  const [downloading, setDownloading] = useState(false);

  const downloadExcel = () => {
    setDownloading(true);
    api.get("/reports/manheim-scan-summary", { params: { from_date: from, to_date: to }, responseType: "blob" })
      .then((res) => {
        const url = URL.createObjectURL(res.data);
        const a = document.createElement("a");
        a.href = url;
        a.download = `manheim_scan_summary_${from}_to_${to}.xlsx`;
        a.click();
        URL.revokeObjectURL(url);
        toast.success("Report downloaded.");
      })
      .catch(() => toast.error("Could not generate the report."))
      .finally(() => setDownloading(false));
  };

  const loadOverview = useCallback((f, t) => {
    setLoading(true);
    api.get("/dashboard/manheim/overview", { params: { from_date: f, to_date: t } })
      .then((r) => setOverview(r.data))
      .catch(() => { setOverview(null); toast.error("Could not load Manheim data."); })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { loadOverview(from, to); }, [from, to, loadOverview]);
  useEffect(() => {
    api.get("/dashboard/manheim/mtd-revenue").then((r) => setMtd(r.data)).catch(() => setMtd(null));
    api.get("/sales/owners").then((r) => setOwners(r.data.owners || [])).catch(() => {});
    api.get("/sales/owner-assignments").then((r) => setOwner(r.data.assignments?.["partner:10"] || "")).catch(() => {});
  }, []);

  const saveOwner = (val) => {
    setOwner(val);
    api.put("/sales/owner-assignment", { entity: "partner:10", sales_owner: val })
      .then(() => toast.success("Sales owner updated."))
      .catch(() => toast.error("Could not update owner."));
  };

  const apply = () => { setFrom(draft.from); setTo(draft.to); };

  const byLoc = (overview?.by_location || []).map((l) => ({ ...l, short: l.name.length > 22 ? l.name.slice(0, 22) + "…" : l.name }));
  const mtdTop = (mtd?.items || []).slice(0, 12).map((l) => ({
    ...l, short: l.name.length > 18 ? l.name.slice(0, 18) + "…" : l.name,
  }));
  const periodLabel = from === to ? from : `${from} → ${to}`;

  return (
    <div className="p-6 lg:p-8 space-y-6 max-w-[1600px] mx-auto" data-testid="manheim-page">
      <DbStatusBadge className="mb-1" />
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 border-b border-white/10 pb-5">
        <div className="flex items-center gap-3">
          <span className="rounded-xl p-2.5 shadow-lg" style={{ background: "linear-gradient(135deg,#1e3a8a,#0891b2)" }}>
            <Gavel size={22} className="text-white" />
          </span>
          <div>
            <h1 className="font-display text-2xl sm:text-3xl font-extrabold tracking-tight text-white leading-none">Manheim</h1>
            <p className="text-[11px] uppercase tracking-[0.22em] text-slate-400 mt-1.5">{overview?.partner_name || "Manheim Auctions-COX"} · ${overview?.rate ?? 1.25}/scan</p>
          </div>
        </div>
        <div className="flex items-end gap-2">
          <div className="flex flex-col">
            <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1">From</label>
            <input type="date" data-testid="manheim-from" className={inputCls} value={draft.from} onChange={(e) => setDraft((d) => ({ ...d, from: e.target.value }))} />
          </div>
          <div className="flex flex-col">
            <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1">To</label>
            <input type="date" data-testid="manheim-to" className={inputCls} value={draft.to} onChange={(e) => setDraft((d) => ({ ...d, to: e.target.value }))} />
          </div>
          <button data-testid="manheim-apply" onClick={apply}
            className="rounded-xl px-4 py-2 text-sm font-bold text-white" style={{ background: "linear-gradient(135deg,#4f8dfd,#2563eb)" }}>
            Apply
          </button>
          <button data-testid="manheim-download-excel" onClick={downloadExcel} disabled={downloading}
            title="Download scan summary (Date, Location, VIN, Year, Make, Model, Mileage) for the selected range"
            className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-bold text-white disabled:opacity-60" style={{ background: "linear-gradient(135deg,#0d9488,#15803d)" }}>
            {downloading ? <Loader2 size={15} className="animate-spin" /> : <Download size={15} />} {downloading ? "Generating…" : "Download Excel"}
          </button>
        </div>
      </div>

      {/* Contract summary bar (item 12) */}
      <div className="rounded-2xl glass border border-[#25304a] p-4 flex flex-wrap items-center gap-x-8 gap-y-3" data-testid="manheim-contract-bar">
        <div className="flex items-center gap-2">
          <FileText size={18} className="text-cyan-300" />
          <div><div className="text-[10px] uppercase tracking-widest text-slate-400">Contract</div>
            <div className="text-sm font-bold text-white">1 MSA</div></div>
        </div>
        <div className="flex items-center gap-2">
          <MapPin size={18} className="text-emerald-300" />
          <div><div className="text-[10px] uppercase tracking-widest text-slate-400">Locations</div>
            <div className="text-sm font-bold text-white">{overview?.active_locations ?? "…"} active</div></div>
        </div>
        <div className="flex items-center gap-2">
          <Wallet size={18} className="text-amber-300" />
          <div><div className="text-[10px] uppercase tracking-widest text-slate-400">Billing</div>
            <div className="text-sm font-bold text-white">${overview?.rate ?? 1.25}/scan · usage-based · no minimum</div></div>
        </div>
        <div className="flex items-center gap-2 ml-auto">
          <UserCircle size={18} className="text-violet-300" />
          <div><div className="text-[10px] uppercase tracking-widest text-slate-400">Sales Owner</div>
            <select data-testid="manheim-owner" value={owner} onChange={(e) => saveOwner(e.target.value)}
              className="mt-0.5 rounded-lg bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-2 py-1 outline-none focus:border-[#4f8dfd]">
              <option value="">Unassigned</option>
              {owners.map((o) => <option key={o} value={o}>{o}</option>)}
            </select></div>
        </div>
      </div>

      {/* MTD Revenue hero card (item 13) */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <StatCard testid="manheim-today" icon={ScanLine} label="Total Scans Today" gradient="linear-gradient(150deg,#2563eb,#0891b2)"
          value={loading ? "…" : num(overview?.today_scans)} sub={overview?.today_label} />
        <StatCard testid="manheim-period-scans" icon={CalendarClock} label="Scans · Selected Period" gradient="linear-gradient(150deg,#7c3aed,#c026d3)"
          value={loading ? "…" : num(overview?.period_scans)} sub={periodLabel} />
        <StatCard testid="manheim-period-revenue" icon={DollarSign} label="Revenue · Selected Period" gradient="linear-gradient(150deg,#0d9488,#15803d)"
          value={loading ? "…" : usd(overview?.period_revenue)} sub={`${num(overview?.period_scans)} scans × $${overview?.rate ?? 1.25}`} />
      </div>

      {/* MTD Revenue (item 13) */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        <div className="md:col-span-1 rounded-2xl p-6 text-white shadow-xl relative overflow-hidden border border-white/10" data-testid="manheim-mtd-card"
          style={{ background: "linear-gradient(150deg,#0d9488,#0891b2)" }}>
          <Wallet size={84} className="absolute -right-3 -top-3 opacity-[0.12]" strokeWidth={1.3} />
          <div className="text-[11px] font-semibold tracking-[0.2em] uppercase opacity-85">MTD Revenue · All Locations</div>
          <div className="mt-2 font-display text-4xl font-extrabold leading-none">{mtd ? usd2(mtd.this_total) : "…"}</div>
          <div className="mt-2 flex items-center gap-2">
            {mtd?.change_pct != null && (
              <span className={`inline-flex items-center gap-1 rounded-full px-2.5 py-1 text-xs font-bold ${mtd.change_pct >= 0 ? "bg-white/25" : "bg-black/30"}`}>
                {mtd.change_pct >= 0 ? <TrendingUp size={13} /> : <TrendingDown size={13} />}{mtd.change_pct >= 0 ? "+" : ""}{mtd.change_pct}%
              </span>
            )}
            <span className="text-[11px] uppercase tracking-widest opacity-65">vs prior MTD {mtd ? usd2(mtd.last_total) : ""}</span>
          </div>
        </div>
        <div className="md:col-span-2 rounded-2xl glass border border-[#25304a] p-6 flex items-center">
          <p className="text-sm text-slate-300 leading-relaxed">
            Manheim is billed strictly on <b className="text-white">usage</b> at <b className="text-white">${overview?.rate ?? 1.25}/scan</b> with no monthly minimum.
            MTD revenue reflects {mtd ? `${(mtd.this_total / (overview?.rate || 1.25)).toLocaleString(undefined, { maximumFractionDigits: 0 })} scans` : "—"} across all active locations so far this month.
          </p>
        </div>
      </div>

      {/* Code cleared & arbitration risk reports (Manheim, selected period) */}
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
        <StatCard testid="manheim-code-cleared" icon={CircleCheckBig} label="Code Cleared" gradient="linear-gradient(135deg,#0d9488,#15803d)"
          value={loading ? "…" : num(overview?.code_cleared)} sub={`scans with codes cleared · ${periodLabel}`} />
        <StatCard testid="manheim-arbitration" icon={ShieldAlert} label="Arbitration Risk Reports Generated" gradient="linear-gradient(135deg,#b45309,#be123c)"
          value={loading ? "…" : num(overview?.arbitration_reports)} sub={`risk reports · ${periodLabel}`} />
      </div>

      {/* BIG hero: scans by location for the period */}
      <Panel title="SCANS BY LOCATION · SELECTED PERIOD" icon={Gavel} color="#22d3ee" testid="manheim-by-location"
        right={<span className="text-xs text-slate-400">{byLoc.length} locations · {periodLabel}</span>}>
        {loading ? (
          <div className="h-80 flex items-center justify-center text-slate-400 text-sm">Loading…</div>
        ) : byLoc.length === 0 ? (
          <div className="h-80 flex items-center justify-center text-slate-400 text-sm">No Manheim scans in this period</div>
        ) : (
          <ResponsiveContainer width="100%" height={Math.max(360, byLoc.length * 30)}>
            <BarChart data={byLoc} layout="vertical" margin={{ top: 4, right: 24, left: 8, bottom: 4 }}>
              <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" horizontal={false} />
              <XAxis type="number" tick={{ fill: "#8a99b5", fontSize: 11 }} />
              <YAxis type="category" dataKey="short" width={170} tick={{ fill: "#8a99b5", fontSize: 11 }} />
              <Tooltip content={<ScanTooltip />} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
              <Bar dataKey="scans" name="Scans" radius={[0, 6, 6, 0]}>
                {byLoc.map((_, i) => <Cell key={i} fill={COLORS[i % COLORS.length]} />)}
              </Bar>
            </BarChart>
          </ResponsiveContainer>
        )}
      </Panel>

      {/* MTD vs prior MTD revenue by location */}
      <Panel title="REVENUE: MTD vs PRIOR-MONTH MTD BY LOCATION" icon={DollarSign} color="#34d399" testid="manheim-mtd"
        right={mtd && <span className="text-xs text-slate-400">{mtd.this_label} vs {mtd.last_label}</span>}>
        {!mtd ? (
          <div className="h-72 flex items-center justify-center text-slate-400 text-sm">Loading…</div>
        ) : (
          <>
            <div className="flex flex-wrap gap-6 mb-4">
              <div><div className="text-[11px] uppercase tracking-widest text-slate-400">{mtd.this_label}</div>
                <div className="font-display text-2xl font-bold text-white">{usd2(mtd.this_total)}</div></div>
              <div><div className="text-[11px] uppercase tracking-widest text-slate-400">{mtd.last_label}</div>
                <div className="font-display text-2xl font-bold text-slate-300">{usd2(mtd.last_total)}</div></div>
            </div>
            <ResponsiveContainer width="100%" height={340}>
              <BarChart data={mtdTop} margin={{ top: 4, right: 16, left: 8, bottom: 60 }}>
                <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" vertical={false} />
                <XAxis dataKey="short" angle={-35} textAnchor="end" interval={0} height={70} tick={{ fill: "#8a99b5", fontSize: 10 }} />
                <YAxis tick={{ fill: "#8a99b5", fontSize: 11 }} tickFormatter={usd} />
                <Tooltip content={<ScanTooltip />} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
                <Legend wrapperStyle={{ fontSize: 12 }} />
                <Bar dataKey="last_revenue" name={mtd.last_label} fill="#64748b" radius={[4, 4, 0, 0]} maxBarSize={26} />
                <Bar dataKey="this_revenue" name={mtd.this_label} fill="#34d399" radius={[4, 4, 0, 0]} maxBarSize={26} />
              </BarChart>
            </ResponsiveContainer>

            <div className="overflow-x-auto max-h-[420px] overflow-y-auto mt-4 rounded-xl border border-white/10">
              <table className="w-full text-sm">
                <thead className="sticky top-0 bg-[#0d1322] text-slate-400 text-[11px] uppercase tracking-wider">
                  <tr>
                    <th className="text-left px-4 py-3">Location</th>
                    <th className="text-right px-4 py-3">{mtd.last_label}</th>
                    <th className="text-right px-4 py-3">{mtd.this_label}</th>
                    <th className="text-right px-4 py-3">% of Total</th>
                    <th className="text-right px-4 py-3">Change</th>
                  </tr>
                </thead>
                <tbody>
                  <tr className="border-t border-white/10 bg-white/[0.04] font-bold" data-testid="manheim-mtd-total">
                    <td className="px-4 py-2.5 text-white">TOTAL · ALL LOCATIONS</td>
                    <td className="px-4 py-2.5 text-right text-slate-300 tabular-nums">{usd2(mtd.last_total)}</td>
                    <td className="px-4 py-2.5 text-right text-white font-display tabular-nums">{usd2(mtd.this_total)}</td>
                    <td className="px-4 py-2.5 text-right text-slate-300 tabular-nums">100%</td>
                    <td className="px-4 py-2.5 text-right">
                      <span className={`inline-flex items-center gap-1 text-xs font-bold ${(mtd.change_pct ?? 0) >= 0 ? "text-emerald-300" : "text-rose-300"}`}>
                        {(mtd.change_pct ?? 0) >= 0 ? <TrendingUp size={13} /> : <TrendingDown size={13} />}
                        {mtd.change_pct == null ? "—" : `${mtd.change_pct >= 0 ? "+" : ""}${mtd.change_pct}%`}
                      </span>
                    </td>
                  </tr>
                  {mtd.items.map((l) => {
                    const up = l.change_pct == null ? true : l.change_pct >= 0;
                    const share = mtd.this_total > 0 ? (l.this_revenue / mtd.this_total) * 100 : 0;
                    return (
                      <tr key={l.id} className="border-t border-white/5 hover:bg-white/[0.03]" data-testid={`manheim-mtd-row-${l.id}`}>
                        <td className="px-4 py-2.5 text-slate-100 font-medium">{l.name}</td>
                        <td className="px-4 py-2.5 text-right text-slate-400 tabular-nums">{usd2(l.last_revenue)}</td>
                        <td className="px-4 py-2.5 text-right text-white font-display font-bold tabular-nums">{usd2(l.this_revenue)}</td>
                        <td className="px-4 py-2.5 text-right text-slate-300 tabular-nums">{share.toFixed(1)}%</td>
                        <td className="px-4 py-2.5 text-right">
                          <span className={`inline-flex items-center gap-1 text-xs font-bold ${up ? "text-emerald-300" : "text-rose-300"}`}>
                            {up ? <TrendingUp size={13} /> : <TrendingDown size={13} />}
                            {l.change_pct == null ? "NEW" : `${up ? "+" : ""}${l.change_pct}%`}
                          </span>
                        </td>
                      </tr>
                    );
                  })}
                </tbody>
              </table>
            </div>
          </>
        )}
      </Panel>
    </div>
  );
}
