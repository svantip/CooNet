import { createContext, useContext, useEffect, useState } from "react";
import { Navigate, useLocation } from "react-router-dom";
import {
  type ApiKey,
  clearApiKey,
  getApiKey,
  getMyKey,
  login as loginRequest,
  logout as logoutRequest,
} from "../api/client";

interface AuthContextValue {
  key: ApiKey | null;
  loading: boolean;
  login: (password: string) => Promise<void>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [key, setKey] = useState<ApiKey | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    if (!getApiKey()) {
      setLoading(false);
      return;
    }
    getMyKey()
      .then((row) => {
        if (row.scope !== "admin") {
          clearApiKey();
          setKey(null);
          return;
        }
        setKey(row);
      })
      .catch(() => {
        clearApiKey();
        setKey(null);
      })
      .finally(() => setLoading(false));
  }, []);

  const login = async (password: string) => {
    const row = await loginRequest(password);
    setKey(row);
  };

  const logout = async () => {
    await logoutRequest();
    setKey(null);
  };

  return (
    <AuthContext.Provider value={{ key, loading, login, logout }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used within AuthProvider");
  return ctx;
}

export function RequireAuth({ children }: { children: React.ReactNode }) {
  const { key, loading } = useAuth();
  const location = useLocation();

  if (loading) return null;
  if (!key) return <Navigate to="/login" state={{ from: location }} replace />;
  return <>{children}</>;
}
