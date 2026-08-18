import { useCallback, useEffect, useRef, useState } from "react";
import { api, API } from "@/lib/api";
import { toast } from "sonner";
import { DbStatusBadge } from "@/components/DbStatusBadge";
import {
  BarChart, Bar, XAxis, YAxis, CartesianGrid, Tooltip, ResponsiveContainer, Cell,
} from "recharts";
import {
  Sparkles, Send, Download, Clock, Info, Lightbulb, Loader2, AlertTriangle, Table2, History,
} from "lucide-react";

const BARS = ["#0A84FF", "#00C896", "#9b6dff", "#22d3ee", "#fbbf24", "#fb7185", "#34d399", "#60a5fa", "#c084fc", "#f59e0b"];
const RANGES = [
  { value: "today", label: "Today" },
  { value: "this_week", label: "This Week" },
  { value: "current_month", label: "This Month" },
  { value: "last_month", label: "Last Month" },
  { value: "this_quarter", label: "This Quarter" },
  { value: "this_year", label: "This Year" },
];

function toCsv(rows) {
  if (!rows?.length) return "";
  const cols = Object.keys(rows[0]);
  const esc = (v) => `"${String(v ?? "").replace(/"/g, '""')}"`;
  return [cols.join(","), ...rows.map((r) => cols.map((c) => esc(r[c])).join(","))].join("\n");
}

export default function AskData() {
  const [question, setQuestion] = useState("");
  const [range, setRange] = useState("");
  const [suggestions, setSuggestions] = useState([]);
  const [recent, setRecent] = useState([]);
  const [result, setResult] = useState(null);
  const [loading, setLoading] = useState(false);
  const [streaming, setStreaming] = useState(false);
  const inputRef = useRef(null);

  const loadRecent = useCallback(() => {
    api.get("/data-assistant/recent").then((r) => setRecent(r.data.recent || [])).catch(() => {});
  }, []);

  useEffect(() => {
    api.get("/data-assistant/suggestions").then((r) => setSuggestions(r.data.suggestions || [])).catch(() => {});
    loadRecent();
  }, [loadRecent]);

  const ask = useCallback(async (q, r) => {
    const text = (q ?? question).trim();
    if (!text) return;
    setLoading(true);
    setStreaming(false);
    setResult(null);
    try {
      const token = localStorage.getItem("cardr_token");
      const resp = await fetch(`${API}/data-assistant/stream`, {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}` },
        body: JSON.stringify({ question: text, date_range: r ?? (range || undefined) }),
      });
      if (!resp.ok || !resp.body) throw new Error("stream failed");
      const reader = resp.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      const handle = (raw) => {
        let ev = "message", data = "";
        for (const ln of raw.split("\n")) {
          if (ln.startsWith("event:")) ev = ln.slice(6).trim();
          else if (ln.startsWith("data:")) data += ln.slice(5).trim();
        }
        if (!data) return;
        let parsed;
        try { parsed = JSON.parse(data); } catch { return; }
        if (ev === "meta") {
          setLoading(false); setStreaming(true);
          setResult({ ...parsed, answer: "" });
        } else if (ev === "delta") {
          setResult((prev) => (prev ? { ...prev, answer: (prev.answer || "") + (parsed.t || "") } : prev));
        } else if (ev === "done") {
          setStreaming(false);
          setResult((prev) => (prev ? { ...prev, answer: parsed.answer || prev.answer } : prev));
          loadRecent();
        }
      };
      // eslint-disable-next-line no-constant-condition
      while (true) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let idx;
        while ((idx = buf.indexOf("\n\n")) >= 0) {
          handle(buf.slice(0, idx));
          buf = buf.slice(idx + 2);
        }
      }
    } catch (e) {
      toast.error("Could not run the query. Please retry.");
    } finally {
      setLoading(false); setStreaming(false);
    }
  }, [question, range, loadRecent]);

  const onChip = (q) => { setQuestion(q); ask(q); };

  const exportCsv = () => {
    const csv = toCsv(result?.table);
    if (!csv) return;
    const blob = new Blob([csv], { type: "text/csv" });
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a");
    a.href = url; a.download = `${result?.intent || "cardr-data"}.csv`; a.click();
    URL.revokeObjectURL(url);
  };

  const table = result?.table || [];
  const cols = table.length ? Object.keys(table[0]) : [];
  const chart = result?.chart;
  const chartData = chart && table.length ? table.slice(0, 12).map((r) => ({
    name: String(r[chart.x_key] ?? ""), value: Number(r[chart.y_key] ?? 0),
  })) : [];
  const fmtTs = result?.timestamp ? new Date(result.timestamp).toLocaleString() : "";

  return (
    <div className="p-6 lg:p-8 space-y-6 max-w-[1200px] mx-auto" data-testid="ask-data-page">
      <DbStatusBadge className="mb-1" />
      <div className="flex flex-col lg:flex-row lg:items-center lg:justify-between gap-4 border-b border-white/10 pb-5">
        <div className="flex items-center gap-3">
          <span className="rounded-xl p-2.5 shadow-lg" style={{ background: "linear-gradient(135deg,#0A84FF,#9b6dff)" }}>
            <Sparkles size={22} className="text-white" />
          </span>
          <div>
            <h1 className="font-display text-2xl sm:text-3xl font-extrabold tracking-tight text-white leading-none">Ask Parry's AI</h1>
            <p className="text-[13px] text-slate-300 mt-1.5">Hey! Ask me anything about CarDr scans, customers, and revenue 👋</p>
          </div>
        </div>
      </div>

      {/* Question input */}
      <div className="rounded-2xl glass border border-[#25304a] p-4">
        <div className="flex flex-col sm:flex-row gap-2">
          <input
            ref={inputRef}
            data-testid="ask-input"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && ask()}
            placeholder="Ask me anything… e.g. top customers this month"
            className="flex-1 rounded-xl bg-[#1a2236] border border-[#2c3850] text-lg text-white px-4 py-4 outline-none focus:border-[#4f8dfd] placeholder:text-slate-500"
          />
          <select data-testid="ask-range" value={range} onChange={(e) => setRange(e.target.value)}
            className="rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-3 outline-none focus:border-[#4f8dfd]">
            <option value="">Auto range</option>
            {RANGES.map((r) => <option key={r.value} value={r.value}>{r.label}</option>)}
          </select>
          <button data-testid="ask-submit" onClick={() => ask()} disabled={loading || streaming}
            className="inline-flex items-center justify-center gap-2 rounded-xl px-5 py-3 text-sm font-bold text-white disabled:opacity-60"
            style={{ background: "linear-gradient(135deg,#0A84FF,#2563eb)" }}>
            {(loading || streaming) ? <Loader2 size={16} className="animate-spin" /> : <Send size={16} />} Ask
          </button>
        </div>
        {/* Suggested chips */}
        <div className="flex flex-wrap gap-2 mt-3" data-testid="ask-suggestions">
          {suggestions.map((s, i) => (
            <button key={i} data-testid={`ask-chip-${i}`} onClick={() => onChip(s)}
              className="text-[12px] rounded-full bg-white/5 hover:bg-white/10 border border-white/10 text-slate-300 hover:text-white px-3 py-1.5 transition-colors">
              {s}
            </button>
          ))}
        </div>
      </div>

      {recent.length > 0 && (
        <div className="rounded-2xl glass border border-[#25304a] p-4" data-testid="ask-recent">
          <div className="flex items-center gap-2 mb-3">
            <History size={15} className="text-violet-300" />
            <h3 className="font-display font-bold tracking-wide text-slate-200 text-xs uppercase">Recent questions</h3>
          </div>
          <div className="flex flex-wrap gap-2">
            {recent.map((r, i) => (
              <button key={i} data-testid={`ask-recent-${i}`} onClick={() => onChip(r.question)}
                title={r.timestamp ? new Date(r.timestamp).toLocaleString() : ""}
                className="text-[12px] rounded-full bg-violet-500/10 hover:bg-violet-500/20 border border-violet-400/20 text-violet-200 hover:text-white px-3 py-1.5 transition-colors">
                {r.question}
              </button>
            ))}
          </div>
        </div>
      )}

      {loading && (
        <div className="rounded-2xl glass border border-[#25304a] p-10 flex items-center justify-center gap-3 text-slate-400">
          <Loader2 className="animate-spin" size={20} /> Running secure query…
        </div>
      )}

      {result && !loading && (
        <>
          {/* Answer card */}
          <div className={`rounded-2xl border p-6 ${result.out_of_scope ? "bg-amber-500/10 border-amber-400/30" : "glass border-[#25304a]"}`} data-testid="ask-answer">
            <div className="flex items-start gap-3">
              <span className="rounded-lg p-2 shrink-0" style={{ background: result.out_of_scope ? "rgba(245,158,11,0.2)" : "linear-gradient(135deg,#0A84FF,#9b6dff)" }}>
                {result.out_of_scope ? <AlertTriangle size={18} className="text-amber-300" /> : <Sparkles size={18} className="text-white" />}
              </span>
              <div className="flex-1 min-w-0">
                {!result.out_of_scope && result.label && (
                  <div className="text-[10px] uppercase tracking-[0.2em] text-slate-400 mb-1">{result.label}{result.coming_soon ? " · coming soon" : ""}</div>
                )}
                <p className="text-lg text-white leading-relaxed font-bold" data-testid="ask-answer-text">
                  {result.answer}
                  {streaming && <span className="inline-block w-2 h-5 bg-cyan-300 ml-1 align-middle animate-pulse rounded-sm" />}
                </p>
                {result.date_range && (
                  <div className="flex flex-wrap items-center gap-3 mt-3 text-[11px] text-slate-400">
                    <span className="inline-flex items-center gap-1"><Clock size={12} /> {fmtTs}</span>
                    <span>Date range: <b className="text-slate-300">{result.date_range.start} → {result.date_range.end}</b></span>
                  </div>
                )}
              </div>
            </div>

            {/* Supporting numbers */}
            {result.metrics && Object.keys(result.metrics).length > 0 && (
              <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-3 mt-5" data-testid="ask-metrics">
                {Object.entries(result.metrics).map(([k, v]) => (
                  <div key={k} className="rounded-xl bg-[#0e1830] border border-[#0A84FF]/30 px-3 py-2.5">
                    <div className="text-[10px] uppercase tracking-widest text-cyan-300/80 font-semibold">{k.replace(/_/g, " ")}</div>
                    <div className="font-display font-extrabold text-cyan-200 text-xl mt-0.5 tabular-nums">
                      {v == null ? "—" : typeof v === "number" ? v.toLocaleString() : String(v)}
                    </div>
                  </div>
                ))}
              </div>
            )}
          </div>

          {/* Chart */}
          {chartData.length > 0 && (
            <div className="rounded-2xl glass border border-[#25304a] p-5" data-testid="ask-chart">
              <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm mb-4">{chart.title}</h3>
              <ResponsiveContainer width="100%" height={Math.max(280, chartData.length * 34)}>
                <BarChart data={chartData} layout="vertical" margin={{ top: 4, right: 24, left: 8, bottom: 4 }}>
                  <CartesianGrid strokeDasharray="3 3" stroke="#ffffff10" horizontal={false} />
                  <XAxis type="number" tick={{ fill: "#8a99b5", fontSize: 11 }} />
                  <YAxis type="category" dataKey="name" width={180} tick={{ fill: "#8a99b5", fontSize: 11 }}
                    tickFormatter={(v) => (v.length > 24 ? v.slice(0, 24) + "…" : v)} />
                  <Tooltip cursor={{ fill: "rgba(255,255,255,0.04)" }}
                    contentStyle={{ background: "#0d1322", border: "1px solid #2c3850", borderRadius: 8 }}
                    formatter={(v) => v.toLocaleString()} />
                  <Bar dataKey="value" radius={[0, 6, 6, 0]}>
                    {chartData.map((_, i) => <Cell key={i} fill={BARS[i % BARS.length]} />)}
                  </Bar>
                </BarChart>
              </ResponsiveContainer>
            </div>
          )}

          {/* Table */}
          {table.length > 0 && (
            <div className="rounded-2xl glass border border-[#25304a] overflow-hidden" data-testid="ask-table">
              <div className="px-5 py-4 border-b border-white/10 flex items-center justify-between">
                <h3 className="font-display font-bold tracking-wide text-slate-100 text-sm flex items-center gap-2"><Table2 size={16} /> Results · {table.length} rows</h3>
                <button data-testid="ask-export-csv" onClick={exportCsv}
                  className="inline-flex items-center gap-1.5 rounded-lg bg-white/5 hover:bg-white/10 border border-white/10 text-slate-200 text-xs font-semibold px-3 py-1.5">
                  <Download size={14} /> Export CSV
                </button>
              </div>
              <div className="overflow-x-auto max-h-[480px] overflow-y-auto">
                <table className="w-full text-sm">
                  <thead className="sticky top-0 bg-[#0d1322] text-slate-400 text-[11px] uppercase tracking-wider">
                    <tr>{cols.map((c) => <th key={c} className={`px-5 py-3 ${typeof table[0][c] === "number" ? "text-right" : "text-left"}`}>{c}</th>)}</tr>
                  </thead>
                  <tbody>
                    {table.map((row, ri) => (
                      <tr key={ri} className="border-t border-white/5 hover:bg-white/[0.03]">
                        {cols.map((c) => (
                          <td key={c} className={`px-5 py-2.5 ${typeof row[c] === "number" ? "text-right text-white font-display font-bold tabular-nums" : "text-slate-300"}`}>
                            {typeof row[c] === "number" ? row[c].toLocaleString() : String(row[c] ?? "")}
                          </td>
                        ))}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </div>
          )}

          {/* Definition + assumptions */}
          {(result.definition || (result.assumptions || []).length > 0) && !result.out_of_scope && (
            <div className="rounded-2xl bg-[#101727] border border-white/10 p-5 space-y-2" data-testid="ask-notes">
              {result.definition && (
                <div className="flex items-start gap-2 text-[12px] text-slate-300">
                  <Info size={14} className="text-cyan-300 mt-0.5 shrink-0" />
                  <span><b className="text-slate-200">Data source / definition:</b> {result.definition}</span>
                </div>
              )}
              {(result.assumptions || []).map((a, i) => (
                <div key={i} className="flex items-start gap-2 text-[12px] text-slate-400">
                  <Lightbulb size={14} className="text-amber-300 mt-0.5 shrink-0" />
                  <span>{a}</span>
                </div>
              ))}
            </div>
          )}
        </>
      )}
    </div>
  );
}
