import { useState } from "react";
import { useNavigate } from "react-router-dom";
import { api, formatApiErrorDetail } from "@/lib/api";
import { useAuth } from "@/context/AuthContext";
import { CarDrLogo } from "@/components/CarDrLogo";
import { DbStatusBadge } from "@/components/DbStatusBadge";
import { Loader2, Lock, Mail } from "lucide-react";

export default function Login() {
  const { login } = useAuth();
  const navigate = useNavigate();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  const submit = async (e) => {
    e.preventDefault();
    setError("");
    setLoading(true);
    try {
      const { data } = await api.post("/auth/login", { email, password });
      login(data);
      navigate("/");
    } catch (err) {
      setError(formatApiErrorDetail(err.response?.data?.detail) || "Login failed");
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen flex items-center justify-center px-4">
      <div className="fixed top-3 left-3 z-10">
        <DbStatusBadge />
      </div>
      <div className="w-full max-w-md animate-rise">
        <div className="flex justify-center mb-8">
          <CarDrLogo size="lg" />
        </div>
        <div className="rounded-2xl glass border border-[#25304a] p-8 shadow-2xl">
          <h1 className="font-display text-2xl font-bold text-white tracking-tight">Scan Intelligence</h1>
          <p className="text-sm text-slate-400 mt-1 mb-6">Sign in to your executive dashboard</p>

          {error && (
            <div data-testid="login-error" className="mb-4 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-300 text-sm px-3 py-2">
              {error}
            </div>
          )}

          <form onSubmit={submit} className="space-y-4">
            <div>
              <label className="text-xs font-semibold uppercase tracking-wider text-slate-400">Email</label>
              <div className="relative mt-1.5">
                <Mail size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
                <input
                  data-testid="login-email-input"
                  type="email"
                  required
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  className="w-full rounded-xl border border-[#2c3850] bg-[#1a2236] pl-9 pr-3 py-2.5 text-slate-100 outline-none focus:border-[#4f8dfd] focus:ring-2 focus:ring-[#4f8dfd]/25 transition"
                  placeholder="parry@cardr.com"
                />
              </div>
            </div>
            <div>
              <label className="text-xs font-semibold uppercase tracking-wider text-slate-400">Password</label>
              <div className="relative mt-1.5">
                <Lock size={16} className="absolute left-3 top-1/2 -translate-y-1/2 text-slate-500" />
                <input
                  data-testid="login-password-input"
                  type="password"
                  required
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="w-full rounded-xl border border-[#2c3850] bg-[#1a2236] pl-9 pr-3 py-2.5 text-slate-100 outline-none focus:border-[#4f8dfd] focus:ring-2 focus:ring-[#4f8dfd]/25 transition"
                  placeholder="••••••••"
                />
              </div>
            </div>
            <button
              data-testid="login-submit-button"
              type="submit"
              disabled={loading}
              className="w-full flex items-center justify-center gap-2 rounded-xl text-white font-semibold py-2.5 transition-opacity hover:opacity-90 disabled:opacity-60"
              style={{ background: "linear-gradient(135deg,#4f8dfd,#22d3ee)" }}
            >
              {loading && <Loader2 size={16} className="animate-spin" />}
              {loading ? "Signing in..." : "Sign In"}
            </button>
          </form>
        </div>
        <p className="text-center text-xs text-slate-500 mt-6">CarDr Scan Intelligence Dashboard</p>
      </div>
    </div>
  );
}
