import { BrowserRouter, Routes, Route, Navigate } from "react-router-dom";
import { useEffect } from "react";
import { Toaster } from "sonner";
import { AuthProvider, useAuth } from "@/context/AuthContext";
import { Sidebar } from "@/components/Sidebar";
import { Loader2 } from "lucide-react";
import Login from "@/pages/Login";
import Dashboard from "@/pages/Dashboard";
import Revenue from "@/pages/Revenue";
import Hardware from "@/pages/Hardware";
import Collection from "@/pages/Collection";
import ScanDetails from "@/pages/ScanDetails";
import Manheim from "@/pages/Manheim";
import Sales from "@/pages/Sales";
import AskData from "@/pages/AskData";

function ProtectedRoute({ children }) {
  const { user } = useAuth();
  if (user === null) {
    return (
      <div className="min-h-screen flex items-center justify-center bg-[#54626f]">
        <Loader2 className="animate-spin text-[#2d97ff]" size={36} />
      </div>
    );
  }
  if (user === false) return <Navigate to="/login" replace />;
  return children;
}

function Shell({ children }) {
  return (
    <div className="flex min-h-screen">
      <Sidebar />
      <main className="flex-1 min-w-0">{children}</main>
    </div>
  );
}

function App() {
  useEffect(() => {
    document.title = "CarDr Scan Intelligence Dashboard";
    const id = setInterval(() => {
      if (document.title !== "CarDr Scan Intelligence Dashboard") {
        document.title = "CarDr Scan Intelligence Dashboard";
      }
    }, 1000);
    return () => clearInterval(id);
  }, []);
  return (
    <AuthProvider>
      <BrowserRouter>
        <Toaster position="top-right" theme="dark" richColors />
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route
            path="/"
            element={
              <ProtectedRoute>
                <Shell>
                  <Dashboard />
                </Shell>
              </ProtectedRoute>
            }
          />
          <Route
            path="/revenue"
            element={
              <ProtectedRoute>
                <Shell>
                  <Revenue />
                </Shell>
              </ProtectedRoute>
            }
          />
          <Route
            path="/hardware"
            element={
              <ProtectedRoute>
                <Shell>
                  <Hardware />
                </Shell>
              </ProtectedRoute>
            }
          />
          <Route
            path="/collection"
            element={
              <ProtectedRoute>
                <Shell>
                  <Collection />
                </Shell>
              </ProtectedRoute>
            }
          />
          <Route
            path="/scans"
            element={
              <ProtectedRoute>
                <Shell>
                  <ScanDetails />
                </Shell>
              </ProtectedRoute>
            }
          />
          <Route
            path="/manheim"
            element={
              <ProtectedRoute>
                <Shell>
                  <Manheim />
                </Shell>
              </ProtectedRoute>
            }
          />
          <Route
            path="/sales"
            element={
              <ProtectedRoute>
                <Shell>
                  <Sales />
                </Shell>
              </ProtectedRoute>
            }
          />
          <Route
            path="/ask"
            element={
              <ProtectedRoute>
                <Shell>
                  <AskData />
                </Shell>
              </ProtectedRoute>
            }
          />
          <Route path="*" element={<Navigate to="/" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  );
}

export default App;
