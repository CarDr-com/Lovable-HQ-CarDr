import { useEffect, useState } from "react";
import { api } from "@/lib/api";

export function DbStatusBadge({ className = "" }) {
  const [status, setStatus] = useState("checking");

  useEffect(() => {
    let alive = true;
    const check = async () => {
      try {
        const { data } = await api.get("/health/db", { timeout: 12000 });
        if (alive) setStatus(data.status === "live" ? "live" : "down");
      } catch {
        if (alive) setStatus("down");
      }
    };
    check();
    const id = setInterval(check, 20000);
    return () => { alive = false; clearInterval(id); };
  }, []);

  const map = {
    checking: { dot: "bg-amber-400", text: "Checking database…", ring: "ring-amber-400/30" },
    live: { dot: "bg-emerald-400", text: "Live database connected", ring: "ring-emerald-400/30" },
    down: { dot: "bg-rose-500", text: "Database offline", ring: "ring-rose-500/30" },
  }[status];

  return (
    <div
      data-testid="db-status-badge"
      data-status={status}
      title={status === "live" ? "Connected to live database" : "No live database connection"}
      className={`inline-flex items-center gap-1.5 rounded-full bg-black/30 border border-white/10 px-2.5 py-1 text-[10px] font-semibold uppercase tracking-wider text-slate-200 ring-1 ${map.ring} ${className}`}
    >
      <span className={`relative flex h-2 w-2`}>
        {status === "live" && <span className={`absolute inline-flex h-full w-full rounded-full ${map.dot} opacity-60 animate-ping`} />}
        <span className={`relative inline-flex h-2 w-2 rounded-full ${map.dot}`} />
      </span>
      {map.text}
    </div>
  );
}
