import { CarDrLogo } from "@/components/CarDrLogo";
import { useAuth } from "@/context/AuthContext";
import { useNavigate, useLocation } from "react-router-dom";
import {
  Gauge, MonitorSmartphone, Users2, Contact, Home, User, FileText,
  Layers, ReceiptText, Settings, LogOut, CircleDollarSign, Table2, Gavel, Target, Sparkles,
  Cpu, Wallet,
} from "lucide-react";

const NAV = [
  { label: "DASHBOARD", icon: Gauge, path: "/" },
  { label: "MANHEIM", icon: Gavel, path: "/manheim" },
  { label: "REVENUE", icon: CircleDollarSign, path: "/revenue" },
  { label: "INVENTORY", icon: Cpu, path: "/hardware" },
  { label: "$ RECEIVED", icon: Wallet, path: "/collection" },
  { label: "SALES", icon: Target, path: "/sales" },
  { label: "ASK PARRY'S AI", icon: Sparkles, path: "/ask", bold: true },
  { label: "SDK DASHBOARD", icon: MonitorSmartphone },
  { label: "SCAN DETAILS", icon: Table2, path: "/scans" },
  { label: "PARTNERS", icon: Users2 },
  { label: "ACCOUNTS", icon: Contact },
  { label: "LOCATIONS", icon: Home },
  { label: "USERS", icon: User },
  { label: "PLANS", icon: Layers },
  { label: "SUBSCRIPTIONS", icon: FileText },
  { label: "INVOICE", icon: ReceiptText },
  { label: "SETTINGS", icon: Settings },
];

export function Sidebar() {
  const { logout } = useAuth();
  const navigate = useNavigate();
  const { pathname } = useLocation();
  return (
    <aside className="w-60 shrink-0 glass border-r border-[#1c2740] flex flex-col h-screen sticky top-0">
      <div className="px-5 py-7 border-b border-[#1c2740]">
        <CarDrLogo />
      </div>
      <nav className="flex-1 py-4 px-3 space-y-1 overflow-y-auto">
        {NAV.map((item) => {
          const Icon = item.icon;
          const enabled = !!item.path;
          const isActive = enabled && pathname === item.path;
          return (
            <button
              key={item.label}
              data-testid={`nav-${item.label.toLowerCase().replace(/ /g, "-")}`}
              disabled={!enabled}
              onClick={() => enabled && navigate(item.path)}
              title={enabled ? "" : "Available in a later phase"}
              className={`group w-full flex items-center gap-3 rounded-xl px-3 py-2.5 text-[13px] tracking-wide transition-colors ${item.bold ? "font-extrabold" : "font-semibold"}
                ${isActive
                  ? "text-white shadow-md"
                  : enabled
                    ? "text-slate-300 hover:bg-white/5 hover:text-white cursor-pointer"
                    : "text-slate-400 hover:bg-white/5 hover:text-slate-200 cursor-not-allowed"}`}
              style={isActive ? { background: "linear-gradient(135deg,#4f8dfd,#2563eb)" } : {}}
            >
              <Icon size={18} strokeWidth={2} />
              {item.label}
            </button>
          );
        })}
      </nav>
      <div className="p-3 border-t border-[#1c2740]">
        <button
          data-testid="logout-button"
          onClick={logout}
          className="w-full flex items-center justify-center gap-2 rounded-xl bg-white/5 hover:bg-rose-500/20 hover:text-rose-300 text-slate-300 text-sm font-bold py-2.5 transition-colors border border-white/5"
        >
          <LogOut size={16} /> LOGOUT
        </button>
      </div>
    </aside>
  );
}
