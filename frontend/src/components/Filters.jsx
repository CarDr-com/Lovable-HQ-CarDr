import { Search, X } from "lucide-react";

function Select({ label, value, onChange, options, testid, numeric = true }) {
  return (
    <select
      data-testid={testid}
      value={value || ""}
      onChange={(e) => {
        const v = e.target.value;
        onChange(v ? (numeric ? Number(v) : v) : null);
      }}
      className="w-full rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2.5 outline-none focus:border-[#4f8dfd] transition cursor-pointer appearance-none"
      style={{ backgroundImage: "url(\"data:image/svg+xml;charset=UTF-8,%3csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 24 24' fill='none' stroke='%238a99b5' stroke-width='2'%3e%3cpath d='M6 9l6 6 6-6'/%3e%3c/svg%3e\")", backgroundRepeat: "no-repeat", backgroundPosition: "right 0.6rem center", backgroundSize: "1rem" }}
    >
      <option value="">{label}</option>
      {options.map((o) => (
        <option key={o.id} value={o.id}>{o.name}</option>
      ))}
    </select>
  );
}

export function Filters({ data, value, onChange, onSearch, onClear, loading }) {
  return (
    <div className="rounded-2xl glass border border-[#25304a] p-5 space-y-4" data-testid="filters-panel">
      <div className="text-sm font-semibold text-slate-200 tracking-wide">Filters</div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-3">
        <Select label="ALL PARTNERS" testid="filter-partner" value={value.partner_id} options={data.partners} onChange={(v) => onChange("partner_id", v)} />
        <Select label="ALL ACCOUNTS" testid="filter-account" value={value.account_id} options={data.accounts} onChange={(v) => onChange("account_id", v)} />
        <Select label="ALL LOCATIONS" testid="filter-location" value={value.location_id} options={data.locations} onChange={(v) => onChange("location_id", v)} />
        <Select label="ALL USERS" testid="filter-user" value={value.user_id} options={data.users} onChange={(v) => onChange("user_id", v)} />
        <Select label="MODULE (ALL)" testid="filter-module" value={value.module} options={data.modules || []} numeric={false} onChange={(v) => onChange("module", v)} />
      </div>

      <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
        <div>
          <label className="text-[11px] uppercase tracking-wider text-slate-400">By: VIN / Make / Model / Year</label>
          <input
            data-testid="filter-search"
            value={value.search || ""}
            onChange={(e) => onChange("search", e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && onSearch()}
            placeholder="Search VIN/Make/Model/Year"
            className="mt-1 w-full rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2.5 outline-none focus:border-[#4f8dfd] placeholder:text-slate-500"
          />
        </div>
        <div>
          <label className="text-[11px] uppercase tracking-wider text-slate-400">From Date</label>
          <input
            data-testid="filter-from-date"
            type="date"
            value={value.from_date}
            onChange={(e) => onChange("from_date", e.target.value)}
            className="mt-1 w-full rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2.5 outline-none focus:border-[#4f8dfd]"
          />
        </div>
        <div>
          <label className="text-[11px] uppercase tracking-wider text-slate-400">To Date</label>
          <input
            data-testid="filter-to-date"
            type="date"
            value={value.to_date}
            onChange={(e) => onChange("to_date", e.target.value)}
            className="mt-1 w-full rounded-xl bg-[#1a2236] border border-[#2c3850] text-sm text-slate-100 px-3 py-2.5 outline-none focus:border-[#4f8dfd]"
          />
        </div>
        <div className="flex items-end gap-2">
          <button
            data-testid="search-button"
            onClick={onSearch}
            disabled={loading}
            className="flex-1 flex items-center justify-center gap-2 rounded-xl text-white font-semibold py-2.5 transition-opacity hover:opacity-90 disabled:opacity-60"
            style={{ background: "linear-gradient(135deg,#4f8dfd,#22d3ee)" }}
          >
            <Search size={16} /> Search
          </button>
          <button
            data-testid="clear-button"
            onClick={onClear}
            className="flex items-center justify-center gap-2 rounded-xl bg-white/5 hover:bg-white/10 text-slate-200 font-semibold px-4 py-2.5 transition-colors border border-white/10"
          >
            <X size={16} /> Clear
          </button>
        </div>
      </div>
    </div>
  );
}
