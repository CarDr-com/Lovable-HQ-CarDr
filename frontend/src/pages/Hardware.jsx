import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { DbStatusBadge } from "@/components/DbStatusBadge";
import { SearchableSelect } from "@/components/SearchableSelect";
import { Cpu, Plus, Pencil, Trash2, X, TrendingUp, Package, Save } from "lucide-react";
import { BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer } from "recharts";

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
const inputCls =
  "w-full rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2.5 outline-none focus:border-[#4f8dfd] placeholder:text-slate-500";


function AdapterTip({ active, payload }) {
  if (!active || !payload?.length) return null;
  const d = payload[0].payload;
  return (
    <div className="rounded-lg bg-[#0d1322] border border-[#2c3850] px-3 py-2 shadow-xl">
      <div className="text-xs text-slate-400">{d.label}</div>
      <div className="font-display font-bold text-white">{d.units.toLocaleString()} units</div>
      <div className="text-[11px] text-amber-300">{usd2(d.revenue)}</div>
    </div>
  );
}


function AdapterModal({ open, onClose, onSaved, editing, months, locations, accounts, defaultMonth }) {
  const [monthVal, setMonthVal] = useState(defaultMonth);
  const [entityType, setEntityType] = useState("location");
  const [entityId, setEntityId] = useState("");
  const [quantity, setQuantity] = useState("");
  const [unitPrice, setUnitPrice] = useState("");
  const [note, setNote] = useState("");
  const [saving, setSaving] = useState(false);

  useEffect(() => {
    if (!open) return;
    if (editing) {
      setMonthVal(editing.month); setEntityType(editing.entity_type);
      setEntityId(editing.entity_id); setQuantity(String(editing.quantity));
      setUnitPrice(String(editing.unit_price)); setNote(editing.note || "");
    } else {
      setMonthVal(defaultMonth); setEntityType("location"); setEntityId("");
      setQuantity(""); setUnitPrice(""); setNote("");
    }
  }, [open, editing, defaultMonth]);

  if (!open) return null;
  const entityOptions = (entityType === "location" ? locations : accounts).map((e) => ({ value: e.id, label: e.name }));
  const qtyN = parseInt(quantity, 10) || 0;
  const priceN = parseFloat(unitPrice) || 0;
  const preview = round2(qtyN * priceN);
  const valid = monthVal && entityId && qtyN > 0 && priceN > 0;

  const submit = () => {
    if (!valid) { toast.error("Fill month, entity, quantity and unit price."); return; }
    setSaving(true);
    const body = { month: monthVal, entity_type: entityType, entity_id: Number(entityId),
      quantity: qtyN, unit_price: priceN, note };
    const req = editing ? api.put(`/revenue/adapters/${editing.id}`, body) : api.post("/revenue/adapters", body);
    req.then(() => { toast.success(editing ? "Adapter entry updated" : "Adapter sale added"); onSaved(); })
      .catch((e) => toast.error(e.response?.data?.detail || "Could not save entry"))
      .finally(() => setSaving(false));
  };

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-black/60 backdrop-blur-sm" data-testid="adapter-modal">
      <div className="w-full max-w-lg rounded-2xl bg-[#0d1322] border border-[#25304a] shadow-2xl overflow-hidden">
        <div className="px-5 py-4 border-b border-white/10 flex items-center justify-between">
          <div className="flex items-center gap-2.5">
            <span className="rounded-lg p-2" style={{ background: "linear-gradient(135deg,#f59e0b,#ea580c)" }}>
              <Cpu size={18} className="text-white" />
            </span>
            <h3 className="font-display font-bold text-slate-100">{editing ? "Edit Adapter Sale" : "Add Adapter Sale"}</h3>
          </div>
          <button data-testid="adapter-modal-close" onClick={onClose} className="text-slate-400 hover:text-slate-200"><X size={20} /></button>
        </div>
        <div className="p-5 space-y-4">
          <div>
            <label className="text-[11px] uppercase tracking-widest text-slate-400 mb-1.5 block">Sale Month</label>
            <select data-testid="adapter-month" className={inputCls} style={selectStyle} value={monthVal} onChange={(e) => setMonthVal(e.target.value)}>
              {months.map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
            </select>
          </div>
          <div>
            <label className="text-[11px] uppercase tracking-widest text-slate-400 mb-1.5 block">Assign To</label>
            <div className="flex gap-2 mb-2.5">
              {["location", "account"].map((t) => (
                <button key={t} type="button" data-testid={`adapter-type-${t}`}
                  onClick={() => { setEntityType(t); setEntityId(""); }}
                  className={`flex-1 rounded-xl px-3 py-2 text-sm font-semibold capitalize border transition-colors ${entityType === t ? "bg-[#f59e0b]/20 border-[#f59e0b]/50 text-amber-200" : "bg-[#1a2236] border-[#2c3850] text-slate-400 hover:border-[#3a4a6a]"}`}>
                  {t}
                </button>
              ))}
            </div>
            <SearchableSelect testid="adapter-entity" value={entityId} onChange={setEntityId}
              placeholder={`Select ${entityType}…`} options={entityOptions} />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="text-[11px] uppercase tracking-widest text-slate-400 mb-1.5 block">Adapter Quantity</label>
              <input data-testid="adapter-quantity" type="number" min="1" className={inputCls} placeholder="e.g. 10"
                value={quantity} onChange={(e) => setQuantity(e.target.value)} />
            </div>
            <div>
              <label className="text-[11px] uppercase tracking-widest text-slate-400 mb-1.5 block">Unit Price ($)</label>
              <input data-testid="adapter-unit-price" type="number" min="0" step="0.01" className={inputCls} placeholder="e.g. 49.99"
                value={unitPrice} onChange={(e) => setUnitPrice(e.target.value)} />
            </div>
          </div>
          <div>
            <label className="text-[11px] uppercase tracking-widest text-slate-400 mb-1.5 block">Note (optional)</label>
            <input data-testid="adapter-note" className={inputCls} placeholder="PO #, batch, etc."
              value={note} onChange={(e) => setNote(e.target.value)} />
          </div>
          <div className="rounded-xl bg-[#141b2d] border border-white/10 px-4 py-3 flex items-center justify-between">
            <span className="text-[11px] uppercase tracking-widest text-slate-400">Adapter Revenue</span>
            <span data-testid="adapter-preview" className="font-display text-2xl font-extrabold text-amber-300">{usd2(preview)}</span>
          </div>
        </div>
        <div className="px-5 py-4 border-t border-white/10 flex justify-end gap-3">
          <button data-testid="adapter-cancel" onClick={onClose} className="rounded-xl px-4 py-2.5 text-sm font-semibold text-slate-300 hover:text-white border border-[#2c3850] hover:border-[#3a4a6a]">Cancel</button>
          <button data-testid="adapter-save" onClick={submit} disabled={saving || !valid}
            className="rounded-xl px-5 py-2.5 text-sm font-bold text-white shadow-lg disabled:opacity-40"
            style={{ background: "linear-gradient(135deg,#f59e0b,#ea580c)" }}>
            {saving ? "Saving…" : editing ? "Save Changes" : "Add Sale"}
          </button>
        </div>
      </div>
    </div>
  );
}


export default function Hardware() {
  const [opts, setOpts] = useState({ partners: [], locations: [], months: [] });
  const [entities, setEntities] = useState({ locations: [], accounts: [] });
  const [month, setMonth] = useState("");
  const [partnerId, setPartnerId] = useState("");
  const [locationId, setLocationId] = useState("");
  const [adapters, setAdapters] = useState([]);
  const [analytics, setAnalytics] = useState(null);
  const [showModal, setShowModal] = useState(false);
  const [editing, setEditing] = useState(null);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    api.get("/dashboard/revenue/options").then((r) => setOpts(r.data)).catch(() => {});
    api.get("/filters").then((r) => setEntities({ locations: r.data.locations || [], accounts: r.data.accounts || [] })).catch(() => {});
  }, []);

  useEffect(() => {
    api.get("/revenue/adapters").then((r) => setAdapters(r.data.items || [])).catch(() => {});
  }, [refreshKey]);

  useEffect(() => {
    const params = {};
    if (partnerId) params.partner_id = partnerId;
    if (locationId) params.location_id = locationId;
    api.get("/revenue/adapters/analytics", { params })
      .then((r) => setAnalytics(r.data)).catch(() => {});
  }, [partnerId, locationId, refreshKey]);

  const activeMonth = month || opts.months?.[0]?.value || "";
  const monthLabel = opts.months?.find((m) => m.value === activeMonth)?.label || fmtMonth(activeMonth);

  const afterMutate = () => { setShowModal(false); setEditing(null); setRefreshKey((k) => k + 1); };
  const deleteAdapter = (a) => {
    api.delete(`/revenue/adapters/${a.id}`)
      .then(() => {
        toast.success("Adapter entry deleted");
        setAdapters((list) => list.filter((x) => x.id !== a.id));
        setRefreshKey((k) => k + 1);
      })
      .catch(() => toast.error("Could not delete entry"));
  };

  const handlePartnerChange = (val) => { setPartnerId(val); setLocationId(""); };
  const partnerLocations = opts.locations?.filter((l) => !partnerId || String(l.partner_id) === String(partnerId)) || [];
  const monthAdapters = adapters.filter((a) => a.month === activeMonth);
  const monthUnits = monthAdapters.reduce((s, a) => s + a.quantity, 0);
  const monthRev = monthAdapters.reduce((s, a) => s + a.revenue, 0);
  const points = analytics?.points || [];
  const hasTrend = (analytics?.total_units || 0) > 0;

  return (
    <div className="p-6 lg:p-8 space-y-6">
      <div className="flex items-center justify-between gap-4 flex-wrap">
        <div>
          <div className="text-[11px] uppercase tracking-widest text-slate-400 mb-1">Inventory</div>
          <h1 className="font-display text-4xl font-extrabold text-white leading-tight">Adapter Inventory</h1>
          <p className="text-sm text-slate-400 mt-1">One-time hardware sales · counted toward Total Revenue on the Revenue page.</p>
        </div>
        <div className="flex items-center gap-3">
          <DbStatusBadge />
          <button data-testid="add-adapter-btn"
            onClick={() => { setEditing(null); setShowModal(true); }}
            className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2.5 text-sm font-bold text-white shadow-lg"
            style={{ background: "linear-gradient(135deg,#f59e0b,#ea580c)" }}>
            <Plus size={16} /> Add Adapter Sale
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="rounded-2xl glass border border-[#25304a] p-4 flex flex-wrap items-center gap-3">
        <select data-testid="hw-month-filter" className={selectCls} style={selectStyle}
          value={activeMonth} onChange={(e) => setMonth(e.target.value)}>
          {(opts.months || []).map((m) => <option key={m.value} value={m.value}>{m.label}</option>)}
        </select>
        <select data-testid="hw-partner-filter" className={selectCls} style={selectStyle}
          value={partnerId} onChange={(e) => handlePartnerChange(e.target.value)}>
          <option value="">All partners</option>
          {(opts.partners || []).map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
        </select>
        <select data-testid="hw-location-filter" className={selectCls} style={selectStyle}
          value={locationId} onChange={(e) => setLocationId(e.target.value)}>
          <option value="">All locations</option>
          {partnerLocations.map((l) => <option key={l.id} value={l.id}>{l.name}</option>)}
        </select>
      </div>

      {/* KPI + Trend */}
      <div className="rounded-2xl glass border border-[#25304a] overflow-hidden" data-testid="adapter-inventory">
        <div className="grid grid-cols-1 lg:grid-cols-3 gap-5 p-5 border-b border-white/10">
          <div className="rounded-xl p-4 text-white border border-white/10 flex flex-col"
            style={{ background: "linear-gradient(150deg,#f59e0b,#ea580c)" }} data-testid="adapter-kpi">
            <div className="text-[11px] font-semibold uppercase tracking-widest opacity-85">Adapters Sold · {monthLabel}</div>
            <div className="font-display text-4xl font-extrabold mt-1 tabular-nums" data-testid="adapter-kpi-units">{monthUnits.toLocaleString()}</div>
            <div className="text-[11px] uppercase tracking-widest opacity-75 mt-1">
              {usd2(monthRev)} revenue · {monthAdapters.length} sale{monthAdapters.length === 1 ? "" : "s"}
            </div>
            <div className="mt-auto pt-3 border-t border-white/20 text-[11px] opacity-90">
              12-mo total: <b className="font-display">{(analytics?.total_units || 0).toLocaleString()}</b> units · {usd0(analytics?.total_revenue)}
            </div>
          </div>
          <div className="lg:col-span-2" data-testid="adapter-trend-chart">
            <div className="text-[10px] uppercase tracking-widest text-slate-400 mb-2 flex items-center gap-1.5">
              <TrendingUp size={12} /> Units Sold by Month · last 12
            </div>
            {hasTrend ? (
              <ResponsiveContainer width="100%" height={220}>
                <BarChart data={points} margin={{ top: 4, right: 8, left: -18, bottom: 0 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" vertical={false} />
                  <XAxis dataKey="short" tick={{ fill: "#8a99b5", fontSize: 10 }} interval={0} axisLine={false} tickLine={false} />
                  <YAxis allowDecimals={false} tick={{ fill: "#8a99b5", fontSize: 10 }} axisLine={false} tickLine={false} width={34} />
                  <Tooltip content={<AdapterTip />} cursor={{ fill: "rgba(255,255,255,0.04)" }} />
                  <Bar dataKey="units" radius={[4, 4, 0, 0]} fill="#f59e0b" maxBarSize={40} />
                </BarChart>
              </ResponsiveContainer>
            ) : (
              <div className="h-[220px] flex items-center justify-center text-slate-400 text-sm rounded-xl bg-[#141b2d] border border-white/5">
                No adapter sales recorded in the last 12 months
              </div>
            )}
          </div>
        </div>

        {/* Table */}
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="bg-[#0d1322] text-slate-400 text-[11px] uppercase tracking-wider">
              <tr>
                <th className="text-left px-5 py-3">Month</th>
                <th className="text-left px-5 py-3">Location / Account</th>
                <th className="text-left px-5 py-3">Type</th>
                <th className="text-right px-5 py-3">Qty</th>
                <th className="text-right px-5 py-3">Unit Price</th>
                <th className="text-right px-5 py-3">Revenue</th>
                <th className="text-left px-5 py-3">Note</th>
                <th className="text-right px-5 py-3">Actions</th>
              </tr>
            </thead>
            <tbody>
              {adapters.length === 0 ? (
                <tr><td colSpan={8} className="px-5 py-10 text-center text-slate-400" data-testid="adapter-empty">No adapter sales recorded yet. Click “Add Adapter Sale” to record one.</td></tr>
              ) : adapters.map((a) => (
                <tr key={a.id} className={`border-t border-white/5 hover:bg-white/[0.03] ${a.month === activeMonth ? "bg-amber-500/[0.06]" : ""}`} data-testid={`adapter-row-${a.id}`}>
                  <td className="px-5 py-3 text-slate-300 whitespace-nowrap">
                    {fmtMonth(a.month)}
                    {a.month === activeMonth && <span className="ml-1.5 text-[9px] text-amber-300 uppercase tracking-wider">current</span>}
                  </td>
                  <td className="px-5 py-3 text-slate-100 font-medium">{a.entity_name}</td>
                  <td className="px-5 py-3">
                    <span className="rounded-full bg-amber-500/15 border border-amber-400/30 text-amber-300 text-[11px] font-semibold px-2 py-0.5 capitalize">{a.entity_type}</span>
                  </td>
                  <td className="px-5 py-3 text-right text-slate-300 tabular-nums">{a.quantity.toLocaleString()}</td>
                  <td className="px-5 py-3 text-right text-slate-300 tabular-nums">{usd2(a.unit_price)}</td>
                  <td className="px-5 py-3 text-right text-white font-display font-bold tabular-nums">{usd2(a.revenue)}</td>
                  <td className="px-5 py-3 text-slate-400 max-w-[220px] truncate">{a.note || "—"}</td>
                  <td className="px-5 py-3">
                    <div className="flex items-center justify-end gap-2">
                      <button data-testid={`adapter-edit-${a.id}`} onClick={() => { setEditing(a); setShowModal(true); }}
                        className="rounded-lg p-1.5 text-slate-400 hover:text-amber-300 hover:bg-white/5" title="Edit"><Pencil size={15} /></button>
                      <button data-testid={`adapter-delete-${a.id}`} onClick={() => deleteAdapter(a)}
                        className="rounded-lg p-1.5 text-slate-400 hover:text-rose-400 hover:bg-white/5" title="Delete"><Trash2 size={15} /></button>
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>

      <OBDUltraSection />

      <AdapterModal
        open={showModal}
        onClose={() => { setShowModal(false); setEditing(null); }}
        onSaved={afterMutate}
        editing={editing}
        months={opts.months || []}
        locations={entities.locations}
        accounts={entities.accounts}
        defaultMonth={activeMonth}
      />
    </div>
  );
}


function OBDUltraSection() {
  const [rows, setRows] = useState([]);
  const [total, setTotal] = useState(0);
  const [defaultHolders, setDefaultHolders] = useState([]);
  const [loading, setLoading] = useState(true);
  const [dirty, setDirty] = useState({}); // id → {holder, quantity, note}
  const [saving, setSaving] = useState(null); // id being saved
  const [newHolder, setNewHolder] = useState("");
  const [newQty, setNewQty] = useState("");

  const load = () => {
    setLoading(true);
    api.get("/inventory/obd-ultra")
      .then((r) => { setRows(r.data.rows || []); setTotal(r.data.total || 0); setDefaultHolders(r.data.default_holders || []); })
      .catch(() => toast.error("Could not load OBD Ultra inventory"))
      .finally(() => setLoading(false));
  };
  useEffect(load, []);

  const setField = (id, k, v) => {
    setDirty((d) => ({ ...d, [id]: { ...(d[id] || rows.find((r) => r.id === id) || {}), [k]: v } }));
  };
  const isDirty = (id) => !!dirty[id];
  const saveRow = (id) => {
    const row = { ...rows.find((r) => r.id === id), ...(dirty[id] || {}) };
    setSaving(id);
    api.put(`/inventory/obd-ultra/${id}`, {
      holder: row.holder, quantity: Number(row.quantity) || 0, note: row.note || "",
    }).then(() => { toast.success("Saved"); load(); setDirty((d) => { const n = { ...d }; delete n[id]; return n; }); })
      .catch(() => toast.error("Save failed"))
      .finally(() => setSaving(null));
  };
  const deleteRow = (id) => {
    if (!window.confirm("Delete this row?")) return;
    api.delete(`/inventory/obd-ultra/${id}`)
      .then(() => { toast.success("Deleted"); load(); })
      .catch(() => toast.error("Delete failed"));
  };
  const addRow = () => {
    if (!newHolder) { toast.error("Choose a holder"); return; }
    api.post("/inventory/obd-ultra", { holder: newHolder, quantity: Number(newQty) || 0, note: "" })
      .then(() => { toast.success("Added"); load(); setNewHolder(""); setNewQty(""); })
      .catch(() => toast.error("Could not add"));
  };

  const usedHolders = new Set(rows.map((r) => r.holder));
  const availableHolders = defaultHolders.filter((h) => !usedHolders.has(h));

  return (
    <div className="rounded-2xl glass border border-[#25304a] overflow-hidden" data-testid="obd-ultra">
      <div className="px-5 py-4 border-b border-white/10 flex items-center justify-between">
        <div className="flex items-center gap-2.5">
          <span className="rounded-lg p-2" style={{ background: "linear-gradient(135deg,#0ea5e9,#0891b2)" }}>
            <Package size={18} className="text-white" />
          </span>
          <div>
            <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm">OBD ULTRA · IN HAND</h3>
            <p className="text-xs text-slate-400 mt-0.5">Units held by team members and shipments in transit.</p>
          </div>
        </div>
        <div className="rounded-xl px-5 py-2.5 text-white shadow border border-white/10"
          style={{ background: "linear-gradient(135deg,#0ea5e9,#0891b2)" }} data-testid="obd-total">
          <div className="text-[10px] uppercase tracking-widest opacity-85 text-right">Total In Hand</div>
          <div className="font-display text-3xl font-extrabold text-right tabular-nums">{total.toLocaleString()}</div>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="bg-[#0d1322] text-slate-400 text-[11px] uppercase tracking-wider">
            <tr>
              <th className="text-left px-5 py-3">Holder</th>
              <th className="text-right px-5 py-3">Quantity</th>
              <th className="text-left px-5 py-3">Note</th>
              <th className="text-right px-5 py-3">Actions</th>
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={4} className="px-5 py-8 text-center text-slate-400">Loading…</td></tr>
            ) : rows.length === 0 ? (
              <tr><td colSpan={4} className="px-5 py-8 text-center text-slate-500">No inventory rows yet.</td></tr>
            ) : rows.map((r) => {
              const eff = { ...r, ...(dirty[r.id] || {}) };
              return (
                <tr key={r.id} className="border-t border-white/5" data-testid={`obd-row-${r.id}`}>
                  <td className="px-5 py-2.5">
                    <select className="rounded-lg bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-2.5 py-1.5 outline-none focus:border-[#4f8dfd]"
                      data-testid={`obd-holder-${r.id}`}
                      value={eff.holder} onChange={(e) => setField(r.id, "holder", e.target.value)}>
                      {[eff.holder, ...defaultHolders.filter((h) => h !== eff.holder)].map((h) => (
                        <option key={h} value={h}>{h}</option>
                      ))}
                    </select>
                  </td>
                  <td className="px-5 py-2.5 text-right">
                    <input type="number" min="0" data-testid={`obd-qty-${r.id}`}
                      className="w-24 rounded-lg bg-[#1a2236] border border-[#2c3850] text-sm text-white text-right px-2.5 py-1.5 outline-none focus:border-[#4f8dfd] tabular-nums"
                      value={eff.quantity ?? 0} onChange={(e) => setField(r.id, "quantity", e.target.value)} />
                  </td>
                  <td className="px-5 py-2.5">
                    <input data-testid={`obd-note-${r.id}`}
                      className="w-full rounded-lg bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-2.5 py-1.5 outline-none focus:border-[#4f8dfd]"
                      placeholder="optional…"
                      value={eff.note ?? ""} onChange={(e) => setField(r.id, "note", e.target.value)} />
                  </td>
                  <td className="px-5 py-2.5">
                    <div className="flex items-center justify-end gap-2">
                      {isDirty(r.id) && (
                        <button data-testid={`obd-save-${r.id}`} onClick={() => saveRow(r.id)} disabled={saving === r.id}
                          className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-bold text-white shadow disabled:opacity-40"
                          style={{ background: "linear-gradient(135deg,#0ea5e9,#0891b2)" }}>
                          <Save size={11} /> {saving === r.id ? "…" : "Save"}
                        </button>
                      )}
                      <button data-testid={`obd-delete-${r.id}`} onClick={() => deleteRow(r.id)}
                        className="rounded-lg p-1.5 text-slate-400 hover:text-rose-400 hover:bg-white/5" title="Delete"><Trash2 size={13} /></button>
                    </div>
                  </td>
                </tr>
              );
            })}
            {/* Add new row */}
            <tr className="border-t border-white/5 bg-white/[0.02]" data-testid="obd-add-row">
              <td className="px-5 py-2.5">
                {availableHolders.length > 0 ? (
                  <select className="rounded-lg bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-2.5 py-1.5 outline-none focus:border-[#4f8dfd]"
                    data-testid="obd-new-holder"
                    value={newHolder} onChange={(e) => setNewHolder(e.target.value)}>
                    <option value="">Select holder…</option>
                    {availableHolders.map((h) => <option key={h} value={h}>{h}</option>)}
                  </select>
                ) : (
                  <input data-testid="obd-new-holder"
                    className="rounded-lg bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-2.5 py-1.5 outline-none focus:border-[#4f8dfd]"
                    placeholder="Custom holder name…"
                    value={newHolder} onChange={(e) => setNewHolder(e.target.value)} />
                )}
              </td>
              <td className="px-5 py-2.5 text-right">
                <input type="number" min="0" data-testid="obd-new-qty"
                  className="w-24 rounded-lg bg-[#1a2236] border border-[#2c3850] text-sm text-white text-right px-2.5 py-1.5 outline-none focus:border-[#4f8dfd] tabular-nums"
                  placeholder="0" value={newQty} onChange={(e) => setNewQty(e.target.value)} />
              </td>
              <td className="px-5 py-2.5 text-slate-500 text-xs italic">Add another holder / location</td>
              <td className="px-5 py-2.5 text-right">
                <button data-testid="obd-add-btn" onClick={addRow} disabled={!newHolder}
                  className="inline-flex items-center gap-1 rounded-lg px-2.5 py-1 text-[11px] font-bold text-white shadow disabled:opacity-40"
                  style={{ background: "linear-gradient(135deg,#0ea5e9,#0891b2)" }}>
                  <Plus size={11} /> Add
                </button>
              </td>
            </tr>
          </tbody>
        </table>
      </div>
    </div>
  );
}
