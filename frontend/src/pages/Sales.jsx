import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { DbStatusBadge } from "@/components/DbStatusBadge";
import {
  Target, ScanLine, CircleCheckBig, ShieldAlert, Snowflake, Save,
  Users2, GitBranchPlus, Plus, TrendingUp,
} from "lucide-react";

const usd = (n) => "$" + (n ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
const num = (n) => (n ?? 0).toLocaleString();

function monthOptions() {
  const out = [];
  const d = new Date();
  for (let i = 0; i < 12; i++) {
    const dt = new Date(d.getFullYear(), d.getMonth() - i, 1);
    const value = `${dt.getFullYear()}-${String(dt.getMonth() + 1).padStart(2, "0")}`;
    out.push({ value, label: dt.toLocaleDateString("en-US", { month: "long", year: "numeric" }) });
  }
  return out;
}

const inputCls = "rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2 outline-none focus:border-[#4f8dfd]";
const STATUS_COLOR = {
  Demo: "text-slate-300", Trial: "text-sky-300", Negotiation: "text-amber-300",
  Converted: "text-emerald-300", Lost: "text-rose-300",
};

function HeroCard({ icon: Icon, label, value, sub, gradient, target, testid }) {
  const pct = target > 0 ? Math.min((parseFloat(String(value).replace(/[^0-9.]/g, "")) / target) * 100, 100) : null;
  return (
    <div className="rounded-2xl p-6 text-white shadow-xl relative overflow-hidden border border-white/10"
      style={{ background: gradient }} data-testid={testid}>
      <Icon size={84} className="absolute -right-3 -top-3 opacity-[0.12]" strokeWidth={1.3} />
      <div className="text-[11px] font-semibold tracking-[0.2em] uppercase opacity-85">{label}</div>
      <div className="mt-2 font-display text-4xl font-extrabold leading-none">{value}</div>
      {sub && <div className="text-[11px] uppercase tracking-widest opacity-65 mt-1.5">{sub}</div>}
      {pct != null && (
        <div className="mt-3">
          <div className="h-1.5 rounded-full bg-white/20 overflow-hidden">
            <div className="h-full rounded-full bg-white/85" style={{ width: `${pct}%` }} />
          </div>
          <div className="text-[10px] mt-1 opacity-75">{pct.toFixed(0)}% of target {usd(target)}</div>
        </div>
      )}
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

const TARGET_FIELDS = [
  { key: "revenue_target", label: "Revenue Target ($)" },
  { key: "total_scans_target", label: "Total Scans Target" },
  { key: "code_clear_revenue_target", label: "Code Clear Revenue Target ($)" },
  { key: "arbitration_revenue_target", label: "Arbitration Revenue Target ($)" },
  { key: "cold_scan_revenue_target", label: "Cold Scan Revenue Target ($)" },
];

export default function Sales() {
  const months = useMemo(monthOptions, []);
  const [month, setMonth] = useState(months[0].value);
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [targets, setTargets] = useState({});
  const [savingTargets, setSavingTargets] = useState(false);
  const [newOwner, setNewOwner] = useState("");

  const load = useCallback((m) => {
    setLoading(true);
    api.get("/sales/overview", { params: { month: m } })
      .then((r) => { setData(r.data); setTargets(r.data.targets || {}); })
      .catch(() => { setData(null); toast.error("Could not load Sales data."); })
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => { load(month); }, [month, load]);

  const saveTargets = () => {
    setSavingTargets(true);
    api.put("/sales/targets", {
      total_scans_target: Number(targets.total_scans_target) || 0,
      revenue_target: Number(targets.revenue_target) || 0,
      code_clear_revenue_target: Number(targets.code_clear_revenue_target) || 0,
      arbitration_revenue_target: Number(targets.arbitration_revenue_target) || 0,
      cold_scan_revenue_target: Number(targets.cold_scan_revenue_target) || 0,
    }, { params: { month } })
      .then(() => { toast.success("Targets saved."); load(month); })
      .catch(() => toast.error("Could not save targets."))
      .finally(() => setSavingTargets(false));
  };

  const updateMeta = (accountId, patch) => {
    api.put(`/sales/account-meta/${accountId}`, patch)
      .then(() => load(month))
      .catch(() => toast.error("Could not update record."));
  };

  const addOwner = () => {
    const name = newOwner.trim();
    if (!name) return;
    api.post("/sales/owners", { name })
      .then((r) => { setData((d) => ({ ...d, owners: r.data.owners })); setNewOwner(""); toast.success(`Added ${name}.`); })
      .catch(() => toast.error("Could not add owner."));
  };

  const m = data?.metrics || {};
  const demo = data?.demo || {};
  const owners = data?.owners || [];
  const statuses = data?.statuses || [];

  return (
    <div className="p-6 lg:p-8 space-y-6 max-w-[1600px] mx-auto" data-testid="sales-page">
      <DbStatusBadge className="mb-1" />
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 border-b border-white/10 pb-5">
        <div className="flex items-center gap-3">
          <span className="rounded-xl p-2.5 shadow-lg" style={{ background: "linear-gradient(135deg,#7c3aed,#2563eb)" }}>
            <Target size={22} className="text-white" />
          </span>
          <div>
            <h1 className="font-display text-2xl sm:text-3xl font-extrabold tracking-tight text-white leading-none">Sales</h1>
            <p className="text-[11px] uppercase tracking-[0.22em] text-slate-400 mt-1.5">Targets · Demo Conversion · Pipeline</p>
          </div>
        </div>
        <div className="flex flex-col">
          <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1">Month</label>
          <select data-testid="sales-month" className={inputCls} value={month} onChange={(e) => setMonth(e.target.value)}>
            {months.map((mo) => <option key={mo.value} value={mo.value}>{mo.label}</option>)}
          </select>
        </div>
      </div>

      {/* Revenue metric hero cards */}
      <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-4 gap-5">
        <HeroCard testid="sales-scan-revenue" icon={ScanLine} label="Scan Revenue" gradient="linear-gradient(150deg,#2563eb,#0891b2)"
          value={loading ? "…" : usd(m.scan_revenue)} target={Number(targets.revenue_target) || 0}
          sub={`${num(m.total_scans)} total scans`} />
        <HeroCard testid="sales-code-clear-revenue" icon={CircleCheckBig} label="Code Clear Revenue" gradient="linear-gradient(150deg,#0d9488,#15803d)"
          value={loading ? "…" : usd(m.code_clear_revenue)} target={Number(targets.code_clear_revenue_target) || 0}
          sub={`${num(m.code_cleared)} clears × $1`} />
        <HeroCard testid="sales-arbitration-revenue" icon={ShieldAlert} label="Arbitration Revenue" gradient="linear-gradient(150deg,#b45309,#be123c)"
          value={loading ? "…" : usd(m.arbitration_revenue)} target={Number(targets.arbitration_revenue_target) || 0}
          sub={`${num(m.arbitration_reports)} reports × $3`} />
        <HeroCard testid="sales-cold-scan-revenue" icon={Snowflake} label="Cold Scan Revenue" gradient="linear-gradient(150deg,#475569,#1e293b)"
          value="Coming Soon" sub="placeholder" />
      </div>

      {/* Monthly targets (editable) */}
      <Panel title="MONTHLY TARGETS" icon={Target} color="#a78bfa" testid="sales-targets"
        right={<button data-testid="sales-save-targets" onClick={saveTargets} disabled={savingTargets}
          className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-bold text-white disabled:opacity-60"
          style={{ background: "linear-gradient(135deg,#7c3aed,#2563eb)" }}>
          <Save size={15} /> {savingTargets ? "Saving…" : "Save Targets"}
        </button>}>
        <p className="text-xs text-slate-400 mb-4 -mt-2">These targets feed the Dashboard goal lines and the Revenue gap-to-target calculations.</p>
        <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-4">
          {TARGET_FIELDS.map((f) => (
            <div key={f.key} className="flex flex-col">
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1">{f.label}</label>
              <input type="number" min="0" data-testid={`sales-target-${f.key}`} className={inputCls}
                value={targets[f.key] ?? 0}
                onChange={(e) => setTargets((t) => ({ ...t, [f.key]: e.target.value }))} />
            </div>
          ))}
        </div>
      </Panel>

      {/* Demo account tracking */}
      <Panel title="DEMO ACCOUNT TRACKING" icon={Users2} color="#22d3ee" testid="sales-demo"
        right={data && <span className="text-xs text-slate-400">{data.month_label}</span>}>
        <div className="grid grid-cols-2 lg:grid-cols-4 gap-4 mb-5">
          {[
            { l: "Demo Scans MTD", v: num(demo.demo_scans_mtd), t: "demo-scans-mtd" },
            { l: "Demo Accounts", v: num(demo.demo_account_count), t: "demo-count" },
            { l: "Converted", v: num(demo.converted_count), t: "demo-converted" },
            { l: "Conversion Rate", v: `${demo.conversion_rate ?? 0}%`, t: "demo-conversion" },
          ].map((s) => (
            <div key={s.t} data-testid={`sales-${s.t}`} className="rounded-xl bg-[#141b2d] border border-white/10 p-4">
              <div className="text-[10px] uppercase tracking-widest text-slate-400">{s.l}</div>
              <div className="font-display text-2xl font-bold text-white mt-1">{s.v}</div>
            </div>
          ))}
        </div>
        <div className="overflow-x-auto rounded-xl border border-white/10">
          <table className="w-full text-sm">
            <thead className="bg-[#0d1322] text-slate-400 text-[11px] uppercase tracking-wider">
              <tr>
                <th className="text-left px-4 py-3">Account</th>
                <th className="text-right px-4 py-3">Scans MTD</th>
                <th className="text-left px-4 py-3">Sales Owner</th>
                <th className="text-left px-4 py-3">Status</th>
                <th className="text-right px-4 py-3">Target Scans</th>
                <th className="text-right px-4 py-3">Last Activity</th>
              </tr>
            </thead>
            <tbody>
              {(demo.accounts || []).map((a) => (
                <tr key={a.id} className="border-t border-white/5 hover:bg-white/[0.03]" data-testid={`sales-demo-row-${a.id}`}>
                  <td className="px-4 py-2.5 text-slate-100 font-medium">{a.name}</td>
                  <td className="px-4 py-2.5 text-right text-white font-display font-bold tabular-nums">{num(a.scans)}</td>
                  <td className="px-4 py-2.5">
                    <select data-testid={`sales-owner-${a.id}`} className={inputCls + " py-1.5"} value={a.owner || ""}
                      onChange={(e) => updateMeta(a.id, { sales_owner: e.target.value })}>
                      <option value="">—</option>
                      {owners.map((o) => <option key={o} value={o}>{o}</option>)}
                    </select>
                  </td>
                  <td className="px-4 py-2.5">
                    <select data-testid={`sales-status-${a.id}`}
                      className={`${inputCls} py-1.5 font-bold ${STATUS_COLOR[a.status] || "text-slate-300"}`}
                      value={a.status || "Demo"}
                      onChange={(e) => updateMeta(a.id, { status: e.target.value })}>
                      {statuses.map((s) => <option key={s} value={s}>{s}</option>)}
                    </select>
                  </td>
                  <td className="px-4 py-2.5 text-right">
                    <input type="number" min="0" data-testid={`sales-target-scans-${a.id}`}
                      className={inputCls + " py-1.5 w-24 text-right"} defaultValue={a.target_scans || 0}
                      onBlur={(e) => {
                        const v = parseInt(e.target.value, 10) || 0;
                        if (v !== (a.target_scans || 0)) updateMeta(a.id, { target_scans: v });
                      }} />
                  </td>
                  <td className="px-4 py-2.5 text-right text-slate-400 tabular-nums">{a.last_activity || "—"}</td>
                </tr>
              ))}
              {!loading && (demo.accounts || []).length === 0 && (
                <tr><td colSpan={6} className="px-4 py-6 text-center text-slate-400 text-sm">No demo accounts.</td></tr>
              )}
            </tbody>
          </table>
        </div>
        {/* Owner management */}
        <div className="flex items-center gap-2 mt-4">
          <input data-testid="sales-new-owner" className={inputCls} placeholder="Add a new sales owner…"
            value={newOwner} onChange={(e) => setNewOwner(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && addOwner()} />
          <button data-testid="sales-add-owner" onClick={addOwner}
            className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-bold text-white"
            style={{ background: "linear-gradient(135deg,#0d9488,#15803d)" }}>
            <Plus size={15} /> Add Owner
          </button>
        </div>
      </Panel>

      {/* Sales pipeline */}
      <Panel title="SALES PIPELINE · TOP OPPORTUNITIES" icon={GitBranchPlus} color="#34d399" testid="sales-pipeline"
        right={<span className="text-xs text-slate-400">{(data?.pipeline || []).length} opportunities</span>}>
        {(data?.pipeline || []).length === 0 ? (
          <div className="py-8 text-center text-slate-400 text-sm">
            Set a <span className="text-slate-200 font-semibold">Target Scans</span> on a demo account below to add it to the pipeline.
          </div>
        ) : (
          <div className="overflow-x-auto rounded-xl border border-white/10">
            <table className="w-full text-sm">
              <thead className="bg-[#0d1322] text-slate-400 text-[11px] uppercase tracking-wider">
                <tr>
                  <th className="text-left px-4 py-3">Customer</th>
                  <th className="text-right px-4 py-3">Current</th>
                  <th className="text-right px-4 py-3">Target</th>
                  <th className="text-left px-4 py-3">Owner</th>
                  <th className="text-left px-4 py-3 w-1/3">Progress</th>
                </tr>
              </thead>
              <tbody>
                {data.pipeline.map((p) => (
                  <tr key={p.id} className="border-t border-white/5" data-testid={`sales-pipeline-row-${p.id}`}>
                    <td className="px-4 py-2.5 text-slate-100 font-medium">{p.name}</td>
                    <td className="px-4 py-2.5 text-right text-white tabular-nums">{num(p.current_scans)}</td>
                    <td className="px-4 py-2.5 text-right text-slate-300 tabular-nums">{num(p.target_scans)}</td>
                    <td className="px-4 py-2.5 text-slate-300">{p.owner || "—"}</td>
                    <td className="px-4 py-2.5">
                      <div className="flex items-center gap-2">
                        <div className="flex-1 h-2 rounded-full bg-white/10 overflow-hidden">
                          <div className="h-full rounded-full" style={{ width: `${p.progress}%`, background: "linear-gradient(90deg,#34d399,#22d3ee)" }} />
                        </div>
                        <span className="text-xs font-bold text-emerald-300 tabular-nums w-12 text-right">{p.progress}%</span>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
        <p className="text-xs text-slate-400 mt-3 flex items-center gap-1.5">
          <TrendingUp size={13} /> Tip: set a Target Scans value on any demo account above to promote it into the pipeline.
        </p>
      </Panel>
    </div>
  );
}
