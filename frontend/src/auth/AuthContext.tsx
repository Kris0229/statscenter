import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { getToken, login as apiLogin, logout as apiLogout, onAuthExpired } from "../api/client";

interface AuthContextValue {
  isAuthenticated: boolean;
  login: (email: string, password: string) => Promise<void>;
  /** Revokes the refresh cookie via the API; local state is cleared either way. */
  logout: () => Promise<void>;
  /** For flows that store tokens themselves outside of login() (e.g.
   * accepting an invite) — call once the access token is stored. */
  markAuthenticated: () => void;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [isAuthenticated, setIsAuthenticated] = useState(() => getToken() !== null);

  // Fires when a background token refresh fails (refresh token itself
  // expired/invalid) — the client already cleared storage, so just flip
  // the flag and let RequireAuth send the user back to /login.
  useEffect(() => onAuthExpired(() => setIsAuthenticated(false)), []);

  const login = useCallback(async (email: string, password: string) => {
    await apiLogin(email, password);
    setIsAuthenticated(true);
  }, []);

  const logout = useCallback(async () => {
    await apiLogout();
    setIsAuthenticated(false);
  }, []);

  const markAuthenticated = useCallback(() => setIsAuthenticated(true), []);

  const value = useMemo(
    () => ({ isAuthenticated, login, logout, markAuthenticated }),
    [isAuthenticated, login, logout, markAuthenticated],
  );

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within an AuthProvider");
  }
  return ctx;
}
