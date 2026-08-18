import { useCallback, useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { DbStatusBadge } from "@/components/DbStatusBadge";
import {
  Wallet, Users2, DollarSign, TrendingUp, ChevronDown, ChevronUp, Search, X, Plus,
  CheckCircle2, Clock, AlertCircle, Sliders, History, Percent, Download, Settings2, AlertTriangle,
} from "lucide-react";

const usd0 = (n) => "$" + (n ?? 0).toLocaleString("en-US", { maximumFractionDigits: 0 });
const usd2 = (n) => "$" + (n ?? 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 });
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
const inputCls =
  "w-full rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2.5 outline-none focus:border-[#4f8dfd] placeholder:text-slate-500";

const STATUS_STYLES = {
  Received: { bg: "bg-emerald-500/15", border: "border-emerald-400/40", text: "text-emerald-300", icon: CheckCircle2 },
  Partial:  { bg: "bg-amber-500/15",   border: "border-amber-400/40",   text: "text-amber-300",   icon: Clock },
  Pending:  { bg: "bg-rose-500/15",    border: "border-rose-400/40",    text: "text-rose-300",    icon: AlertCircle },
};


function StatusBadge({ status }) {
  const s = STATUS_STYLES[status] || STATUS_STYLES.Pending;
  const Icon = s.icon;
  return (
    <span data-testid={`status-${status?.toLowerCase()}`} className={`inline-flex items-center gap-1 rounded-full ${s.bg} border ${s.border} ${s.text} text-[10px] font-semibold uppercase tracking-wider px-2 py-0.5`}>
      <Icon size={11} /> {status}
    </span>
  );
}


function SummaryCard({ label, value, sub, icon: Icon, tone = "cyan", testid }) {
  const gradients = {
    cyan: "linear-gradient(150deg,#0ea5e9,#0891b2)",
    emerald: "linear-gradient(150deg,#059669,#0d9488)",
    amber: "linear-gradient(150deg,#f59e0b,#ea580c)",
    rose: "linear-gradient(150deg,#e11d48,#be123c)",
    violet: "linear-gradient(150deg,#7c3aed,#c026d3)",
    slate: "linear-gradient(150deg,#334155,#1e293b)",
  };
  return (
    <div className="rounded-2xl p-5 text-white shadow-lg border border-white/10 relative overflow-hidden"
      data-testid={testid} style={{ background: gradients[tone] }}>
      <Icon size={72} className="absolute -right-3 -top-3 opacity-[0.14]" strokeWidth={1.3} />
      <div className="text-[11px] font-semibold uppercase tracking-widest opacity-85">{label}</div>
      <div className="font-display text-3xl font-extrabold mt-1.5 tabular-nums">{value}</div>
      {sub && <div className="text-[11px] uppercase tracking-widest opacity-75 mt-1">{sub}</div>}
    </div>
  );
}


function PaymentModal({ open, row, onClose, onSaved }) {
  const [amount, setAmount] = useState("");
  const [date, setDate] = useState(() => new Date().toISOString().slice(0, 10));
  const [reference, setReference] = useState("");
  const [notes, setNotes] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (open) { setAmount(""); setDate(new Date().toISOString().slice(0, 10)); setReference(""); setNotes(""); }
  }, [open]);
  if (!open || !row) return null;
  const amt = parseFloat(amount) || 0;
  const updatedReceived = row.amount_received + amt;
  const remainingPending = Math.max(0, row.effective_amount_due - updatedReceived);
  const valid = amt > 0 && date;

  const submit = () => {
    if (!valid) { toast.error("Amount and date are required"); return; }
    setSaving(true);
    api.post("/collections/payment", {
      partner_id: row.partner_id, month: row.month,
      amount: amt, payment_date: date, reference, notes,
    }).then(() => { toast.success("Payment recorded"); onSaved(); })
      .catch((e) => toast.error(e.response?.data?.detail || "Could not record payment"))
      .finally(() => setSaving(false));
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm" data-testid="payment-modal">
      <div className="w-full max-w-lg rounded-2xl bg-[#0d1322] border border-[#25304a] shadow-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-white/10 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <span className="rounded-lg p-2" style={{ background: "linear-gradient(135deg,#059669,#0d9488)" }}>
              <Wallet size={18} className="text-white" />
            </span>
            <div>
              <h3 className="font-display font-bold text-slate-100">Record Payment</h3>
              <p className="text-[11px] text-slate-400">{row.partner_name} · {fmtMonth(row.month)}</p>
            </div>
          </div>
          <button data-testid="payment-modal-close" onClick={onClose} className="text-slate-400 hover:text-slate-200"><X size={20} /></button>
        </div>
        <div className="p-5 space-y-4">
          {/* Read-only context */}
          <div className="grid grid-cols-3 gap-2 rounded-xl bg-[#141b2d] border border-white/10 p-3 text-center">
            <div>
              <div className="text-[10px] uppercase tracking-widest text-slate-400">Amount Due</div>
              <div className="font-display font-bold text-white tabular-nums">{usd2(row.effective_amount_due)}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-widest text-slate-400">Previously Received</div>
              <div className="font-display font-bold text-emerald-300 tabular-nums">{usd2(row.amount_received)}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-widest text-slate-400">Pending</div>
              <div className="font-display font-bold text-rose-300 tabular-nums">{usd2(row.pending)}</div>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">New Payment Amount ($)</label>
              <input data-testid="payment-amount" type="number" min="0" step="0.01" className={inputCls}
                value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="0.00" />
            </div>
            <div>
              <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Payment Date</label>
              <input data-testid="payment-date" type="date" className={inputCls}
                value={date} onChange={(e) => setDate(e.target.value)} />
            </div>
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Reference (check #, wire ID, etc.)</label>
            <input data-testid="payment-reference" className={inputCls}
              value={reference} onChange={(e) => setReference(e.target.value)} placeholder="ACH-12345" />
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Notes</label>
            <textarea data-testid="payment-notes" rows={2} className={inputCls}
              value={notes} onChange={(e) => setNotes(e.target.value)} />
          </div>

          {/* Preview */}
          <div className="grid grid-cols-2 gap-3 rounded-xl bg-emerald-500/[0.08] border border-emerald-400/25 p-3">
            <div>
              <div className="text-[10px] uppercase tracking-widest text-slate-400">Updated Total Received</div>
              <div className="font-display font-bold text-emerald-200 tabular-nums text-lg" data-testid="payment-updated-received">{usd2(updatedReceived)}</div>
            </div>
            <div>
              <div className="text-[10px] uppercase tracking-widest text-slate-400">Remaining Pending</div>
              <div className="font-display font-bold text-white tabular-nums text-lg" data-testid="payment-remaining-pending">{usd2(remainingPending)}</div>
            </div>
          </div>
        </div>
        <div className="px-5 py-4 border-t border-white/10 flex justify-end gap-3">
          <button data-testid="payment-cancel" onClick={onClose} className="rounded-xl px-4 py-2.5 text-sm font-semibold text-slate-300 hover:text-white border border-[#2c3850] hover:border-[#3a4a6a]">Cancel</button>
          <button data-testid="payment-save" onClick={submit} disabled={saving || !valid}
            className="rounded-xl px-5 py-2.5 text-sm font-bold text-white shadow-lg disabled:opacity-40"
            style={{ background: "linear-gradient(135deg,#059669,#0d9488)" }}>
            {saving ? "Saving…" : "Record Payment"}
          </button>
        </div>
      </div>
    </div>
  );
}


function AdjustmentModal({ open, row, onClose, onSaved }) {
  const [amount, setAmount] = useState("");
  const [reason, setReason] = useState("");
  const [saving, setSaving] = useState(false);
  useEffect(() => { if (open) { setAmount(""); setReason(""); } }, [open]);
  if (!open || !row) return null;
  const amt = parseFloat(amount) || 0;
  const submit = () => {
    if (!amt || !reason) { toast.error("Amount and reason required"); return; }
    setSaving(true);
    api.post("/collections/adjustment", {
      partner_id: row.partner_id, month: row.month, amount: amt, reason,
    }).then(() => { toast.success("Adjustment recorded"); onSaved(); })
      .catch((e) => toast.error(e.response?.data?.detail || "Could not adjust"))
      .finally(() => setSaving(false));
  };
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm" data-testid="adjustment-modal">
      <div className="w-full max-w-md rounded-2xl bg-[#0d1322] border border-[#25304a] shadow-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-white/10 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <span className="rounded-lg p-2" style={{ background: "linear-gradient(135deg,#f59e0b,#c026d3)" }}>
              <Sliders size={18} className="text-white" />
            </span>
            <div>
              <h3 className="font-display font-bold text-slate-100">Manual Adjustment</h3>
              <p className="text-[11px] text-slate-400">{row.partner_name} · {fmtMonth(row.month)}</p>
            </div>
          </div>
          <button data-testid="adjustment-modal-close" onClick={onClose} className="text-slate-400 hover:text-slate-200"><X size={20} /></button>
        </div>
        <div className="p-5 space-y-4">
          <p className="text-xs text-slate-400">Signed amount — enter a negative number to reduce the amount due (write-off / credit); positive to increase it. This never overwrites payments; it appends to the audit trail.</p>
          <div>
            <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Adjustment Amount ($)</label>
            <input data-testid="adjustment-amount" type="number" step="0.01" className={inputCls}
              value={amount} onChange={(e) => setAmount(e.target.value)} placeholder="-200.00" />
          </div>
          <div>
            <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Reason</label>
            <textarea data-testid="adjustment-reason" rows={3} className={inputCls}
              value={reason} onChange={(e) => setReason(e.target.value)} placeholder="e.g. credit for scan miscount" />
          </div>
        </div>
        <div className="px-5 py-4 border-t border-white/10 flex justify-end gap-3">
          <button data-testid="adjustment-cancel" onClick={onClose} className="rounded-xl px-4 py-2.5 text-sm font-semibold text-slate-300 hover:text-white border border-[#2c3850] hover:border-[#3a4a6a]">Cancel</button>
          <button data-testid="adjustment-save" onClick={submit} disabled={saving}
            className="rounded-xl px-5 py-2.5 text-sm font-bold text-white shadow-lg disabled:opacity-40"
            style={{ background: "linear-gradient(135deg,#f59e0b,#c026d3)" }}>
            {saving ? "Saving…" : "Record Adjustment"}
          </button>
        </div>
      </div>
    </div>
  );
}


function PartnerDetailDrawer({ partnerId, month, onClose }) {
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!partnerId) return;
    setLoading(true);
    api.get(`/collections/${partnerId}/history?months=12`)
      .then((r) => setData(r.data))
      .catch(() => toast.error("Could not load history"))
      .finally(() => setLoading(false));
  }, [partnerId]);

  if (!partnerId) return null;
  const current = data?.history?.find((h) => h.month === month) || data?.history?.[0];

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/50 backdrop-blur-sm" data-testid="partner-drawer" onClick={onClose}>
      <div className="w-full max-w-3xl bg-[#0b111f] border-l border-[#25304a] shadow-2xl overflow-y-auto"
        onClick={(e) => e.stopPropagation()}>
        <div className="px-6 py-4 border-b border-white/10 flex items-center justify-between sticky top-0 bg-[#0b111f] z-10">
          <div>
            <h3 className="font-display text-2xl font-extrabold text-white">{data?.partner_name || "…"}</h3>
            <p className="text-[11px] text-slate-400 uppercase tracking-widest mt-0.5">Collection History · Partner #{partnerId}</p>
          </div>
          <button data-testid="drawer-close" onClick={onClose} className="text-slate-400 hover:text-slate-200"><X size={22} /></button>
        </div>
        {loading ? (
          <div className="px-6 py-10 text-center text-slate-400">Loading…</div>
        ) : (
          <div className="p-6 space-y-5">
            {/* Current Month */}
            {current && (
              <div className="rounded-2xl border border-white/10 bg-[#141b2d] p-5">
                <div className="flex items-center justify-between mb-3">
                  <div>
                    <div className="text-[10px] uppercase tracking-widest text-slate-400">Current Month</div>
                    <div className="font-display font-bold text-white">{fmtMonth(current.month)}</div>
                  </div>
                  <StatusBadge status={current.status} />
                </div>
                <div className="grid grid-cols-4 gap-3">
                  <div><div className="text-[10px] uppercase text-slate-400">Amount Due</div><div className="font-display text-lg font-bold text-white tabular-nums">{usd2(current.effective_amount_due)}</div></div>
                  <div><div className="text-[10px] uppercase text-slate-400">Received</div><div className="font-display text-lg font-bold text-emerald-300 tabular-nums">{usd2(current.amount_received)}</div></div>
                  <div><div className="text-[10px] uppercase text-slate-400">Pending</div><div className="font-display text-lg font-bold text-rose-300 tabular-nums">{usd2(current.pending)}</div></div>
                  <div><div className="text-[10px] uppercase text-slate-400">Payments</div><div className="font-display text-lg font-bold text-white tabular-nums">{current.payments_count}</div></div>
                </div>
              </div>
            )}

            {/* Overall */}
            {data?.overall && (
              <div className="rounded-2xl border border-emerald-400/20 bg-emerald-500/[0.05] p-5">
                <div className="text-[10px] uppercase tracking-widest text-emerald-300 mb-2">Overall Collection Performance · last 12 months</div>
                <div className="grid grid-cols-3 gap-3">
                  <div><div className="text-[10px] uppercase text-slate-400">Total Due</div><div className="font-display text-lg font-bold text-white tabular-nums">{usd0(data.overall.amount_due)}</div></div>
                  <div><div className="text-[10px] uppercase text-slate-400">Total Received</div><div className="font-display text-lg font-bold text-emerald-300 tabular-nums">{usd0(data.overall.amount_received)}</div></div>
                  <div><div className="text-[10px] uppercase text-slate-400">Collection %</div><div className="font-display text-lg font-bold text-white tabular-nums">{data.overall.collection_pct}%</div></div>
                </div>
              </div>
            )}

            {/* History table */}
            <div className="rounded-2xl border border-white/10 overflow-hidden">
              <div className="px-4 py-3 bg-[#0d1322] flex items-center gap-2">
                <History size={14} className="text-slate-400" />
                <h4 className="text-[11px] font-bold uppercase tracking-widest text-slate-300">Historical Collections</h4>
              </div>
              <table className="w-full text-xs">
                <thead className="bg-[#0d1322] text-slate-500 uppercase text-[10px] tracking-widest">
                  <tr>
                    <th className="text-left px-4 py-2">Month</th>
                    <th className="text-right px-3 py-2">Amount Due</th>
                    <th className="text-right px-3 py-2">Received</th>
                    <th className="text-right px-3 py-2">Pending</th>
                    <th className="text-left px-3 py-2">Latest Payment</th>
                    <th className="text-left px-3 py-2">Status</th>
                  </tr>
                </thead>
                <tbody>
                  {(data?.history || []).map((h) => (
                    <tr key={h.month} className="border-t border-white/5" data-testid={`history-row-${h.month}`}>
                      <td className="px-4 py-2 text-slate-100 font-medium">{fmtMonth(h.month)}</td>
                      <td className="px-3 py-2 text-right text-white tabular-nums">{usd2(h.effective_amount_due)}</td>
                      <td className="px-3 py-2 text-right text-emerald-300 tabular-nums">{usd2(h.amount_received)}</td>
                      <td className="px-3 py-2 text-right text-rose-300 tabular-nums">{usd2(h.pending)}</td>
                      <td className="px-3 py-2 text-slate-400">{h.latest_payment_date || "—"}</td>
                      <td className="px-3 py-2"><StatusBadge status={h.status} /></td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>

            {/* Payments list for current month */}
            {current && current.payments?.length > 0 && (
              <div className="rounded-2xl border border-white/10 overflow-hidden">
                <div className="px-4 py-3 bg-[#0d1322]">
                  <h4 className="text-[11px] font-bold uppercase tracking-widest text-slate-300">Payments · {fmtMonth(current.month)}</h4>
                </div>
                <table className="w-full text-xs">
                  <thead className="bg-[#0d1322] text-slate-500 uppercase text-[10px] tracking-widest">
                    <tr>
                      <th className="text-left px-4 py-2">Date</th>
                      <th className="text-right px-3 py-2">Amount</th>
                      <th className="text-left px-3 py-2">Reference</th>
                      <th className="text-left px-3 py-2">Notes</th>
                      <th className="text-left px-3 py-2">Recorded By</th>
                    </tr>
                  </thead>
                  <tbody>
                    {current.payments.map((p) => (
                      <tr key={p._id} className="border-t border-white/5">
                        <td className="px-4 py-2 text-slate-100">{p.payment_date}</td>
                        <td className="px-3 py-2 text-right text-emerald-300 font-display font-bold tabular-nums">{usd2(p.amount)}</td>
                        <td className="px-3 py-2 text-slate-300">{p.reference || "—"}</td>
                        <td className="px-3 py-2 text-slate-400 max-w-[220px] truncate">{p.notes || "—"}</td>
                        <td className="px-3 py-2 text-slate-500 text-[10px]">{p.recorded_by || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            {/* Adjustments audit trail */}
            {current && current.adjustments?.length > 0 && (
              <div className="rounded-2xl border border-amber-400/20 overflow-hidden">
                <div className="px-4 py-3 bg-amber-500/[0.06]">
                  <h4 className="text-[11px] font-bold uppercase tracking-widest text-amber-300">Adjustments · Audit Trail</h4>
                </div>
                <table className="w-full text-xs">
                  <thead className="bg-[#0d1322] text-slate-500 uppercase text-[10px] tracking-widest">
                    <tr>
                      <th className="text-left px-4 py-2">When</th>
                      <th className="text-right px-3 py-2">Amount</th>
                      <th className="text-left px-3 py-2">Reason</th>
                      <th className="text-left px-3 py-2">User</th>
                    </tr>
                  </thead>
                  <tbody>
                    {current.adjustments.map((a) => (
                      <tr key={a._id} className="border-t border-white/5">
                        <td className="px-4 py-2 text-slate-300">{(a.at || "").slice(0, 10)}</td>
                        <td className={`px-3 py-2 text-right font-display font-bold tabular-nums ${a.amount < 0 ? "text-rose-300" : "text-emerald-300"}`}>{a.amount > 0 ? "+" : ""}{usd2(a.amount)}</td>
                        <td className="px-3 py-2 text-slate-300">{a.reason}</td>
                        <td className="px-3 py-2 text-slate-500 text-[10px]">{a.user || "—"}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}
          </div>
        )}
      </div>
    </div>
  );
}


// ---------------------------------------------------------------------------
// Main page
// ---------------------------------------------------------------------------
function OverdueAlerts() {
  const [data, setData] = useState(null);
  useEffect(() => {
    api.get("/collections/overdue", { params: { months: 12 } })
      .then((r) => setData(r.data))
      .catch(() => {});
  }, []);
  const buckets = data?.buckets;
  const configs = [
    { key: "90+", label: "90+ days", from: "#e11d48", to: "#be123c", icon: AlertCircle },
    { key: "60-89", label: "60–89 days", from: "#ea580c", to: "#c2410c", icon: AlertTriangle },
    { key: "30-59", label: "30–59 days", from: "#f59e0b", to: "#d97706", icon: Clock },
  ];
  const rowsToShow = configs.filter((c) => (buckets?.[c.key]?.count ?? 0) > 0);
  if (!rowsToShow.length) return null;
  return (
    <div className="rounded-2xl border border-rose-400/30 bg-rose-500/[0.05] p-4 space-y-3" data-testid="overdue-alerts">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <AlertTriangle size={18} className="text-rose-300" />
          <h3 className="font-display font-bold text-slate-100 text-sm uppercase tracking-widest">
            Overdue Balances
          </h3>
        </div>
        <div className="text-[10px] uppercase tracking-widest text-slate-400">
          As of {data?.as_of} · Net-{data?.due_days} terms
        </div>
      </div>
      <div className="grid grid-cols-1 lg:grid-cols-3 gap-3">
        {rowsToShow.map((c) => {
          const b = buckets[c.key];
          const Icon = c.icon;
          return (
            <div key={c.key} className="rounded-xl p-4 text-white shadow-lg border border-white/10 relative overflow-hidden"
              style={{ background: `linear-gradient(150deg,${c.from},${c.to})` }}
              data-testid={`overdue-bucket-${c.key}`}>
              <Icon size={80} className="absolute -right-4 -top-4 opacity-[0.16]" strokeWidth={1.3} />
              <div className="flex items-baseline justify-between mb-1">
                <div className="text-[11px] font-semibold uppercase tracking-widest opacity-85">{c.label} overdue</div>
                <div className="text-[11px] opacity-85">{b.count} line{b.count === 1 ? "" : "s"}</div>
              </div>
              <div className="font-display text-2xl font-extrabold tabular-nums" data-testid={`overdue-amount-${c.key}`}>
                {usd0(b.amount)}
              </div>
              <ul className="mt-2 text-xs space-y-0.5">
                {(b.lines || []).slice(0, 4).map((p, i) => (
                  <li key={`${p.partner_id}-${p.month}-${i}`} className="flex items-center justify-between gap-2 text-white/90">
                    <span className="truncate">{p.partner_name} <span className="opacity-70">· {fmtMonth(p.month)}</span></span>
                    <span className="tabular-nums font-medium whitespace-nowrap">{usd0(p.pending)} · {p.days_overdue}d</span>
                  </li>
                ))}
                {(b.lines || []).length > 4 && (
                  <li className="text-white/70 text-[10px]">+ {b.lines.length - 4} more</li>
                )}
              </ul>
            </div>
          );
        })}
      </div>
    </div>
  );
}


function SettingsModal({ open, onClose, onSaved }) {
  const [dueDays, setDueDays] = useState(15);
  const [loading, setLoading] = useState(false);
  const [saving, setSaving] = useState(false);
  const [bulkMonth, setBulkMonth] = useState("");
  const [bulkPreview, setBulkPreview] = useState(null);
  const [bulkBusy, setBulkBusy] = useState(false);
  const [bulkConfirm, setBulkConfirm] = useState("");
  useEffect(() => {
    if (!open) return;
    setLoading(true);
    setBulkPreview(null);
    setBulkConfirm("");
    api.get("/collections/settings").then((r) => setDueDays(r.data.due_days ?? 15))
      .finally(() => setLoading(false));
  }, [open]);
  if (!open) return null;
  const submit = () => {
    setSaving(true);
    api.put("/collections/settings", { due_days: Number(dueDays) || 0 })
      .then(() => { toast.success("Payment terms saved"); onSaved(); })
      .catch(() => toast.error("Could not save settings"))
      .finally(() => setSaving(false));
  };
  const runBulk = (dryRun) => {
    if (!/^\d{4}-\d{2}$/.test(bulkMonth)) {
      toast.error("Pick a target month (YYYY-MM)");
      return;
    }
    setBulkBusy(true);
    api.post("/collections/bulk-receive", { through_month: bulkMonth, dry_run: dryRun })
      .then((r) => {
        if (dryRun) {
          setBulkPreview(r.data);
        } else {
          toast.success(`Marked ${r.data.rows_updated} invoices received · $${(r.data.total_marked_received || 0).toLocaleString("en-US", { minimumFractionDigits: 2 })} total`);
          setBulkPreview(null);
          setBulkMonth("");
          setBulkConfirm("");
          onSaved();
        }
      })
      .catch((e) => toast.error(e.response?.data?.detail || "Bulk action failed"))
      .finally(() => setBulkBusy(false));
  };
  const canCommit = bulkPreview && bulkConfirm === "MARK RECEIVED";
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm" data-testid="settings-modal">
      <div className="w-full max-w-lg rounded-2xl bg-[#0d1322] border border-[#25304a] shadow-2xl overflow-hidden max-h-[90vh] overflow-y-auto">
        <div className="px-5 py-4 border-b border-white/10 flex items-center justify-between sticky top-0 bg-[#0d1322]">
          <h3 className="font-display font-bold text-slate-100">Collection Settings</h3>
          <button data-testid="settings-close" onClick={onClose} className="text-slate-400 hover:text-slate-200"><X size={20} /></button>
        </div>
        <div className="p-5 space-y-5">
          {/* Payment terms */}
          <div>
            <label className="text-[10px] uppercase tracking-widest text-slate-400 mb-1 block">Default Payment Terms (days after month-end)</label>
            <input data-testid="settings-due-days" type="number" min="0" max="365" className={inputCls}
              value={loading ? "" : dueDays}
              onChange={(e) => setDueDays(e.target.value)}
              placeholder="15" />
            <p className="text-[11px] text-slate-500 mt-1.5">Net-N terms — used to compute overdue buckets. Example: 15 = due 15 days after the last day of the billing month.</p>
            <div className="flex justify-end mt-2">
              <button data-testid="settings-save" onClick={submit} disabled={saving}
                className="rounded-lg px-4 py-1.5 text-xs font-bold text-white shadow-lg disabled:opacity-40"
                style={{ background: "linear-gradient(135deg,#0ea5e9,#0891b2)" }}>
                {saving ? "Saving…" : "Save Terms"}
              </button>
            </div>
          </div>

          {/* Bulk mark received */}
          <div className="border-t border-white/10 pt-4">
            <label className="text-[10px] uppercase tracking-widest text-rose-300 mb-1 block flex items-center gap-1.5">
              <AlertTriangle size={12} /> Danger Zone · Bulk Mark Received
            </label>
            <p className="text-[11px] text-slate-500 mb-2">
              Adds a synthetic payment for every partner-month with pending balance up through the target month
              (inclusive). Preserves partial-payment history — only the remaining balance is paid. Fully audit-logged.
            </p>
            <div className="flex items-center gap-2">
              <input data-testid="bulk-month" type="month" className={`${inputCls} flex-1`}
                value={bulkMonth}
                onChange={(e) => { setBulkMonth(e.target.value); setBulkPreview(null); setBulkConfirm(""); }} />
              <button data-testid="bulk-preview-btn" onClick={() => runBulk(true)} disabled={bulkBusy || !bulkMonth}
                className="rounded-lg px-4 py-2 text-xs font-bold text-white shadow border border-white/10 bg-white/5 hover:bg-white/10 disabled:opacity-40 whitespace-nowrap">
                {bulkBusy && !bulkPreview ? "…" : "Preview"}
              </button>
            </div>
            {bulkPreview && (
              <div className="mt-3 rounded-xl border border-amber-400/30 bg-amber-500/[0.06] p-3" data-testid="bulk-preview">
                <div className="text-[11px] text-amber-200 font-semibold mb-1">
                  Dry-run · through {bulkPreview.through_month}
                </div>
                <div className="grid grid-cols-3 gap-2 text-[11px]">
                  <div>
                    <div className="text-[10px] text-slate-400 uppercase tracking-widest">Invoices</div>
                    <div className="font-display font-extrabold text-white text-lg tabular-nums">{bulkPreview.rows_updated}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-400 uppercase tracking-widest">Partners</div>
                    <div className="font-display font-extrabold text-white text-lg tabular-nums">{bulkPreview.partners_updated}</div>
                  </div>
                  <div>
                    <div className="text-[10px] text-slate-400 uppercase tracking-widest">Total $</div>
                    <div className="font-display font-extrabold text-emerald-300 text-lg tabular-nums">
                      ${(bulkPreview.total_marked_received || 0).toLocaleString("en-US", { minimumFractionDigits: 2, maximumFractionDigits: 2 })}
                    </div>
                  </div>
                </div>
                {bulkPreview.rows_updated > 0 && (
                  <>
                    <label className="text-[10px] uppercase tracking-widest text-slate-400 mt-3 mb-1 block">
                      Type <b className="text-rose-300 font-mono">MARK RECEIVED</b> to confirm
                    </label>
                    <input data-testid="bulk-confirm-input" type="text" className={inputCls}
                      value={bulkConfirm} onChange={(e) => setBulkConfirm(e.target.value)}
                      placeholder="MARK RECEIVED" />
                    <div className="flex justify-end mt-2">
                      <button data-testid="bulk-commit-btn" onClick={() => runBulk(false)} disabled={bulkBusy || !canCommit}
                        className="rounded-lg px-4 py-2 text-xs font-bold text-white shadow-lg disabled:opacity-40"
                        style={{ background: canCommit ? "linear-gradient(135deg,#059669,#047857)" : "#374151" }}>
                        {bulkBusy ? "Marking…" : `Commit — mark ${bulkPreview.rows_updated} invoices received`}
                      </button>
                    </div>
                  </>
                )}
                {bulkPreview.rows_updated === 0 && (
                  <p className="text-[11px] text-slate-400 mt-2">No pending invoices in that window — everything is already received.</p>
                )}
              </div>
            )}
          </div>
        </div>
        <div className="px-5 py-4 border-t border-white/10 flex justify-end gap-3">
          <button data-testid="settings-cancel" onClick={onClose} className="rounded-xl px-4 py-2.5 text-sm font-semibold text-slate-300 hover:text-white border border-[#2c3850]">Close</button>
        </div>
      </div>
    </div>
  );
}


function monthOptions() {
  const now = new Date();
  const opts = [];
  // Show 12 previous months, current, and 2 future months.
  for (let i = -12; i <= 2; i++) {
    const d = new Date(now.getFullYear(), now.getMonth() + i, 1);
    const value = `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}`;
    opts.push({ value, label: d.toLocaleString("en-US", { month: "long", year: "numeric" }) });
  }
  return opts.reverse();
}


export default function Collection() {
  const months = useMemo(monthOptions, []);
  const [month, setMonth] = useState(() => {
    // Default to prior calendar month per finance workflow.
    const n = new Date();
    const p = new Date(n.getFullYear(), n.getMonth() - 1, 1);
    return `${p.getFullYear()}-${String(p.getMonth() + 1).padStart(2, "0")}`;
  });
  const [statusFilter, setStatusFilter] = useState("all");
  const [search, setSearch] = useState("");
  const [data, setData] = useState(null);
  const [loading, setLoading] = useState(true);
  const [sortKey, setSortKey] = useState(null); // null = server default (Pending/Partial first)
  const [sortDir, setSortDir] = useState("desc");
  const [payingRow, setPayingRow] = useState(null);
  const [adjustingRow, setAdjustingRow] = useState(null);
  const [drawerPartner, setDrawerPartner] = useState(null);
  const [settingsOpen, setSettingsOpen] = useState(false);

  const load = useCallback(() => {
    setLoading(true);
    const params = { month };
    if (statusFilter && statusFilter !== "all") params.status = statusFilter;
    if (search) params.search = search;
    api.get("/collections", { params })
      .then((r) => setData(r.data))
      .catch(() => toast.error("Could not load collections"))
      .finally(() => setLoading(false));
  }, [month, statusFilter, search]);

  useEffect(() => { load(); }, [load]);

  const downloadCsv = async () => {
    try {
      const r = await api.get("/collections/export", { params: { month }, responseType: "blob" });
      const url = window.URL.createObjectURL(new Blob([r.data], { type: "text/csv" }));
      const a = document.createElement("a");
      a.href = url;
      a.download = `received_report_${month}.csv`;
      document.body.appendChild(a); a.click(); a.remove();
      window.URL.revokeObjectURL(url);
    } catch (_e) {
      toast.error("Could not export CSV");
    }
  };

  const rows = useMemo(() => {
    const arr = [...(data?.rows || [])];
    if (!sortKey) return arr;
    const dir = sortDir === "asc" ? 1 : -1;
    const getV = (r) => {
      if (sortKey === "partner_name") return (r.partner_name || "").toLowerCase();
      if (sortKey === "amount_due") return r.effective_amount_due || 0;
      if (sortKey === "amount_received") return r.amount_received || 0;
      if (sortKey === "pending") return r.pending || 0;
      if (sortKey === "latest_payment_date") return r.latest_payment_date || "";
      if (sortKey === "status") return { Pending: 0, Partial: 1, Received: 2 }[r.status] ?? 3;
      return 0;
    };
    arr.sort((a, b) => {
      const av = getV(a), bv = getV(b);
      if (av < bv) return -1 * dir;
      if (av > bv) return 1 * dir;
      return 0;
    });
    return arr;
  }, [data, sortKey, sortDir]);

  const toggleSort = (k) => {
    if (sortKey === k) { setSortDir((d) => d === "asc" ? "desc" : "asc"); }
    else { setSortKey(k); setSortDir(k === "partner_name" ? "asc" : "desc"); }
  };

  const s = data?.summary || {};
  const monthLabel = data?.month_label || fmtMonth(month);

  const Th = ({ k, children, align = "left" }) => (
    <th className={`text-${align} px-4 py-3 cursor-pointer select-none hover:text-white transition-colors`} onClick={() => toggleSort(k)} data-testid={`sort-${k}`}>
      <span className="inline-flex items-center gap-1">
        {children}
        {sortKey === k && (sortDir === "asc" ? <ChevronUp size={12} /> : <ChevronDown size={12} />)}
      </span>
    </th>
  );

  return (
    <div className="p-6 lg:p-8 space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <div className="text-[11px] uppercase tracking-widest text-slate-400 mb-1">$ Received</div>
          <h1 className="font-display text-4xl font-extrabold text-white leading-tight">Monthly Collections</h1>
          <p className="text-sm text-slate-400 mt-1">Track partner receivables · record partial payments · reconcile with revenue.</p>
        </div>
        <DbStatusBadge />
      </div>

      {/* Overdue alerts */}
      <OverdueAlerts />

      {/* Summary cards */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        <SummaryCard testid="sum-partners" icon={Users2} tone="cyan" label={`Partners · ${monthLabel}`}
          value={s.total_partners ?? "…"}
          sub={`${s.fully_received ?? 0} paid · ${s.partially_received ?? 0} partial · ${s.pending_collections ?? 0} pending`} />
        <SummaryCard testid="sum-due" icon={DollarSign} tone="slate" label="Total Amount Due"
          value={loading ? "…" : usd0(s.total_amount_due)}
          sub="live, net of DL commission" />
        <SummaryCard testid="sum-received" icon={CheckCircle2} tone="emerald" label="Total Received"
          value={loading ? "…" : usd0(s.total_received)}
          sub={`${s.fully_received ?? 0} fully · ${s.partially_received ?? 0} partial`} />
        <SummaryCard testid="sum-pending" icon={AlertCircle} tone="rose" label="Total Pending"
          value={loading ? "…" : usd0(s.total_pending)}
          sub={<span>Collection · <b>{(s.collection_pct ?? 0).toFixed(1)}%</b></span>} />
      </div>

      {/* Filters */}
      <div className="rounded-2xl glass border border-[#25304a] p-4 flex flex-wrap items-center gap-3">
        <select data-testid="month-filter" className={selectCls} style={selectStyle}
          value={month} onChange={(e) => setMonth(e.target.value)}>
          {months.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
        </select>
        <select data-testid="status-filter" className={selectCls} style={selectStyle}
          value={statusFilter} onChange={(e) => setStatusFilter(e.target.value)}>
          <option value="all">All statuses</option>
          <option value="received">Received</option>
          <option value="partial">Partial</option>
          <option value="pending">Pending</option>
        </select>
        <div className="relative flex-1 min-w-[240px]">
          <Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
          <input data-testid="search-input" className={`${inputCls} pl-9`}
            placeholder="Search partner name or ID…"
            value={search} onChange={(e) => setSearch(e.target.value)} />
        </div>
        <button data-testid="download-csv" onClick={downloadCsv}
          className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-sm font-bold text-white shadow border border-white/10 bg-white/5 hover:bg-white/10">
          <Download size={15} /> Download month report
        </button>
        <button data-testid="collections-settings-btn" onClick={() => setSettingsOpen(true)}
          className="inline-flex items-center gap-1.5 rounded-xl px-3 py-2.5 text-sm font-bold text-slate-300 hover:text-white shadow border border-white/10 bg-white/5 hover:bg-white/10"
          title="Payment terms">
          <Settings2 size={15} />
        </button>
      </div>

      {/* Table */}
      <div className="rounded-2xl glass border border-[#25304a] overflow-hidden" data-testid="collections-table">
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-[#0d1322] text-slate-400 text-[11px] uppercase tracking-wider">
              <tr>
                <Th k="partner_name">Partner</Th>
                <th className="text-left px-3 py-3">Partner ID</th>
                <th className="text-left px-3 py-3">Location(s)</th>
                <th className="text-left px-3 py-3">Billing Month</th>
                <Th k="amount_due" align="right">Amount Due</Th>
                <Th k="amount_received" align="right">Received</Th>
                <Th k="pending" align="right">Pending</Th>
                <Th k="status">Status</Th>
                <Th k="latest_payment_date">Latest Payment</Th>
                <th className="text-left px-3 py-3">Reference</th>
                <th className="text-right px-4 py-3">Actions</th>
              </tr>
            </thead>
            <tbody>
              {loading ? (
                <tr><td colSpan={11} className="px-5 py-10 text-center text-slate-400" data-testid="collections-loading">Loading…</td></tr>
              ) : rows.length === 0 ? (
                <tr><td colSpan={11} className="px-5 py-10 text-center text-slate-400" data-testid="collections-empty">No collections match your filters.</td></tr>
              ) : rows.map((r) => {
                const latestPay = r.payments && r.payments.length > 0 ? r.payments[r.payments.length - 1] : null;
                return (
                  <tr key={`${r.partner_id}-${r.month}`} className="border-t border-white/5 hover:bg-white/[0.03]" data-testid={`row-${r.partner_id}`}>
                    <td className="px-4 py-3">
                      <button data-testid={`open-drawer-${r.partner_id}`}
                        onClick={() => setDrawerPartner(r.partner_id)}
                        className="text-slate-100 font-medium hover:text-cyan-300">
                        {r.partner_name}
                      </button>
                    </td>
                    <td className="px-3 py-3 text-slate-500 text-xs">#{r.partner_id}</td>
                    <td className="px-3 py-3 text-slate-400 text-xs">{r.location_count} loc{r.location_count === 1 ? "" : "s"}</td>
                    <td className="px-3 py-3 text-slate-300 text-xs">{fmtMonth(r.month)}</td>
                    <td className="px-3 py-3 text-right text-white font-display font-bold tabular-nums">{usd2(r.effective_amount_due)}</td>
                    <td className="px-3 py-3 text-right text-emerald-300 tabular-nums">{usd2(r.amount_received)}</td>
                    <td className="px-3 py-3 text-right text-rose-300 tabular-nums">{usd2(r.pending)}</td>
                    <td className="px-3 py-3"><StatusBadge status={r.status} /></td>
                    <td className="px-3 py-3 text-slate-400 text-xs">{r.latest_payment_date || "—"}</td>
                    <td className="px-3 py-3 text-slate-400 text-xs max-w-[160px] truncate">{latestPay?.reference || "—"}</td>
                    <td className="px-4 py-3">
                      <div className="flex items-center justify-end gap-2">
                        <button data-testid={`pay-btn-${r.partner_id}`} onClick={() => setPayingRow(r)}
                          className="rounded-lg px-2.5 py-1 text-[11px] font-bold text-white shadow"
                          style={{ background: "linear-gradient(135deg,#059669,#0d9488)" }}>
                          <Plus size={11} className="inline mr-0.5" /> Payment
                        </button>
                        <button data-testid={`adj-btn-${r.partner_id}`} onClick={() => setAdjustingRow(r)}
                          title="Manual adjustment"
                          className="rounded-lg p-1.5 text-slate-400 hover:text-amber-300 hover:bg-white/5">
                          <Sliders size={13} />
                        </button>
                      </div>
                    </td>
                  </tr>
                );
              })}
            </tbody>
            {!loading && rows.length > 0 && (
              <tfoot className="bg-[#0d1322] border-t-2 border-white/20" data-testid="collections-footer">
                <tr>
                  <td colSpan={4} className="px-4 py-3 font-display font-bold text-slate-100 text-[11px] uppercase tracking-widest">Totals · {monthLabel}</td>
                  <td className="px-3 py-3 text-right text-white font-display font-bold tabular-nums">{usd2(s.total_amount_due)}</td>
                  <td className="px-3 py-3 text-right text-emerald-300 font-display font-bold tabular-nums">{usd2(s.total_received)}</td>
                  <td className="px-3 py-3 text-right text-rose-300 font-display font-bold tabular-nums">{usd2(s.total_pending)}</td>
                  <td colSpan={4} className="px-3 py-3 text-right text-slate-400 text-xs">
                    <Percent size={12} className="inline mr-1" /> Collection <span className="text-white font-display font-bold text-base tabular-nums ml-1">{(s.collection_pct ?? 0).toFixed(1)}%</span>
                  </td>
                </tr>
              </tfoot>
            )}
          </table>
        </div>
      </div>

      <PaymentModal open={!!payingRow} row={payingRow}
        onClose={() => setPayingRow(null)} onSaved={() => { setPayingRow(null); load(); }} />
      <AdjustmentModal open={!!adjustingRow} row={adjustingRow}
        onClose={() => setAdjustingRow(null)} onSaved={() => { setAdjustingRow(null); load(); }} />
      <SettingsModal open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onSaved={() => { setSettingsOpen(false); load(); }} />
      {drawerPartner && (
        <PartnerDetailDrawer partnerId={drawerPartner} month={month}
          onClose={() => setDrawerPartner(null)} />
      )}
    </div>
  );
}
