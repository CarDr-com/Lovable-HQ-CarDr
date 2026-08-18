import { FileText, ShieldAlert, ChevronLeft, ChevronRight, RotateCcw } from "lucide-react";

const RISK_COLOR = {
  high: "text-rose-400",
  medium: "text-amber-300",
  low: "text-emerald-300",
};

export function ScanTable({ data, loading, page, onPage }) {
  const items = data?.items || [];
  const total = data?.total || 0;
  const pageSize = data?.page_size || 25;
  const totalPages = Math.max(1, Math.ceil(total / pageSize));

  return (
    <div className="rounded-2xl glass border border-[#25304a] overflow-hidden" data-testid="scan-table">
      <div className="flex items-center justify-between px-5 py-4 border-b border-[#25304a]">
        <h3 className="font-display font-bold tracking-wide text-slate-100">SCAN DETAILS</h3>
        <span className="text-sm text-slate-400">{total.toLocaleString()} results</span>
      </div>

      <div className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead>
            <tr className="bg-[#0d1322] text-slate-400">
              {["Reports", "Date & Time", "Report ID", "VIN", "Vehicle", "Mileage", "Username", "Location", "Partner", "Total", "OEM", "Generic", "Reset"].map((h, i) => (
                <th key={i} className="text-left font-semibold px-3 py-3 whitespace-nowrap text-[11px] uppercase tracking-wide">{h}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {loading ? (
              <tr><td colSpan={13} className="text-center py-12 text-slate-400">Loading scans…</td></tr>
            ) : items.length === 0 ? (
              <tr><td colSpan={13} className="text-center py-12 text-slate-400">No scans found for the selected filters.</td></tr>
            ) : (
              items.map((s, i) => (
                <tr key={i} className="border-b border-[#1c2740] hover:bg-white/[0.03] transition-colors" data-testid={`scan-row-${i}`}>
                  <td className="px-3 py-3">
                    <div className="flex items-center gap-2">
                      <a
                        href={s.scan_report_url} target="_blank" rel="noopener noreferrer"
                        data-testid={`scan-report-link-${i}`}
                        title="Open Scan Report (PDF)"
                        className="text-[#4f8dfd] hover:text-[#22d3ee] transition-colors"
                      >
                        <FileText size={18} />
                      </a>
                      {s.arbitration_report_url ? (
                        <a
                          href={s.arbitration_report_url} target="_blank" rel="noopener noreferrer"
                          data-testid={`arbitration-report-link-${i}`}
                          title={`Arbitration Risk Report${s.arb_risk ? ` · ${s.arb_risk} risk` : ""}`}
                          className={`${RISK_COLOR[(s.arb_risk || "").toLowerCase()] || "text-slate-300"} hover:opacity-80 transition-opacity`}
                        >
                          <ShieldAlert size={18} />
                        </a>
                      ) : (
                        <span className="text-slate-600" title="No arbitration report"><ShieldAlert size={18} /></span>
                      )}
                    </div>
                  </td>
                  <td className="px-3 py-3 whitespace-nowrap text-slate-300">{s.datetime}</td>
                  <td className="px-3 py-3 whitespace-nowrap font-medium text-[#22d3ee]">{s.report_id}</td>
                  <td className="px-3 py-3 whitespace-nowrap font-mono text-xs text-slate-300">{s.vin}</td>
                  <td className="px-3 py-3 text-slate-100">{s.vehicle}</td>
                  <td className="px-3 py-3 whitespace-nowrap text-slate-400">{s.mileage ? `${Number(s.mileage).toLocaleString()} mi` : "-"}</td>
                  <td className="px-3 py-3 text-slate-400 max-w-[150px] truncate">{s.username || "-"}</td>
                  <td className="px-3 py-3 text-slate-400 max-w-[150px] truncate">{s.location || "-"}</td>
                  <td className="px-3 py-3 text-slate-400 max-w-[150px] truncate">{s.partner}</td>
                  <td className="px-3 py-3 font-display font-bold text-rose-300">{s.total_codes}</td>
                  <td className="px-3 py-3 font-display text-amber-300">{s.oem_codes}</td>
                  <td className="px-3 py-3 font-display text-slate-200">{s.generic_codes}</td>
                  <td className="px-3 py-3">{s.code_reset ? <RotateCcw size={16} className="text-emerald-400" /> : <span className="text-slate-600">-</span>}</td>
                </tr>
              ))
            )}
          </tbody>
        </table>
      </div>

      <div className="flex items-center justify-between px-5 py-3 border-t border-[#25304a]">
        <span className="text-xs text-slate-400">Page {page} of {totalPages}</span>
        <div className="flex gap-2">
          <button
            data-testid="prev-page"
            disabled={page <= 1 || loading}
            onClick={() => onPage(page - 1)}
            className="flex items-center gap-1 rounded-lg bg-white/5 hover:bg-white/10 disabled:opacity-40 text-slate-200 text-sm px-3 py-1.5 transition-colors border border-white/10"
          >
            <ChevronLeft size={15} /> Prev
          </button>
          <button
            data-testid="next-page"
            disabled={page >= totalPages || loading}
            onClick={() => onPage(page + 1)}
            className="flex items-center gap-1 rounded-lg bg-white/5 hover:bg-white/10 disabled:opacity-40 text-slate-200 text-sm px-3 py-1.5 transition-colors border border-white/10"
          >
            Next <ChevronRight size={15} />
          </button>
        </div>
      </div>
    </div>
  );
}
