import { createContext, useContext, useEffect, useState } from "react";
import { api } from "@/lib/api";

const AuthContext = createContext(null);

export function AuthProvider({ children }) {
  const [user, setUser] = useState(null); // null = checking, false = guest, object = authed
  const token = localStorage.getItem("cardr_token");

  useEffect(() => {
    if (!token) {
      setUser(false);
      return;
    }
    api
      .get("/auth/me")
      .then((r) => setUser(r.data))
      .catch(() => {
        localStorage.removeItem("cardr_token");
        setUser(false);
      });
  }, [token]);

  const login = (data) => {
    localStorage.setItem("cardr_token", data.access_token);
    setUser(data.user);
  };

  const logout = () => {
    localStorage.removeItem("cardr_token");
    setUser(false);
    window.location.href = "/login";
  };

  return <AuthContext.Provider value={{ user, login, logout }}>{children}</AuthContext.Provider>;
}

export const useAuth = () => useContext(AuthContext);
