import { useCallback, useEffect, useState } from "react";
import { api } from "@/lib/api";
import { toast } from "sonner";
import { Filters } from "@/components/Filters";
import { ScanTable } from "@/components/ScanTable";
import { DbStatusBadge } from "@/components/DbStatusBadge";
import { Table2 } from "lucide-react";

const today = () => new Date().toLocaleDateString("en-CA");

const defaults = () => ({
  partner_id: null, account_id: null, location_id: null, user_id: null,
  module: null, search: "", from_date: today(), to_date: today(),
});

const dimParams = (f) => {
  const p = {};
  ["partner_id", "account_id", "location_id", "user_id"].forEach((k) => { if (f[k]) p[k] = f[k]; });
  if (f.module) p.module = f.module;
  return p;
};

const toParams = (f) => {
  const p = { from_date: f.from_date, to_date: f.to_date, ...dimParams(f) };
  if (f.search) p.search = f.search;
  return p;
};

export default function ScanDetails() {
  const [filterData, setFilterData] = useState({ partners: [], accounts: [], locations: [], users: [], modules: [] });
  const [draft, setDraft] = useState(defaults());
  const [applied, setApplied] = useState(defaults());
  const [page, setPage] = useState(1);
  const [scans, setScans] = useState(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    api.get("/filters").then((r) => {
      setFilterData(r.data);
      const et = r.data.server_today;
      if (et) {
        setDraft((d) => ({ ...d, from_date: et, to_date: et }));
        setApplied((a) => ({ ...a, from_date: et, to_date: et }));
      }
    }).catch(() => {});
  }, []);

  const loadScans = useCallback(async (f, pg) => {
    setLoading(true);
    try {
      const r = await api.get("/dashboard/scans", { params: { ...toParams(f), page: pg, page_size: 25 } });
      setScans(r.data);
    } catch (e) {
      toast.error("Could not load scan details. Please retry.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => { loadScans(applied, page); }, [applied, page, loadScans]);

  const onChange = (field, val) => setDraft((d) => ({ ...d, [field]: val }));
  const onSearch = () => { setPage(1); setApplied({ ...draft }); };
  const onClear = () => { const d = defaults(); setDraft(d); setPage(1); setApplied(d); };

  return (
    <div className="p-6 lg:p-8 space-y-6 max-w-[1600px] mx-auto">
      <DbStatusBadge className="mb-1" />
      <div className="flex items-center gap-3 border-b border-white/10 pb-5">
        <span className="rounded-xl p-2.5 shadow-lg" style={{ background: "linear-gradient(135deg,#4f8dfd,#22d3ee)" }}>
          <Table2 size={22} className="text-white" />
        </span>
        <div>
          <h1 className="font-display text-2xl sm:text-3xl font-extrabold tracking-tight text-white leading-none">Scan Details</h1>
          <p className="text-[11px] uppercase tracking-[0.22em] text-slate-400 mt-1.5">Search & explore individual scans</p>
        </div>
      </div>

      <Filters
        data={filterData}
        value={draft}
        onChange={onChange}
        onSearch={onSearch}
        onClear={onClear}
        loading={loading}
      />

      <ScanTable data={scans} loading={loading} page={page} onPage={setPage} />
    </div>
  );
}
