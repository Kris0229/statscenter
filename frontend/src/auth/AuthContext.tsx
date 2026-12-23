import { useQueryClient } from "@tanstack/react-query";
import type { QueryClient } from "@tanstack/react-query";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import type { ReactNode } from "react";

import { getToken, login as apiLogin, logout as apiLogout, onAuthExpired } from "../api/client";
import { clearViewLeague } from "./viewLeague";
import { clearLifeData } from "../life/lifeCache";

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

function clearAccountData(queryClient: QueryClient): void {
  clearViewLeague();
  queryClient.removeQueries({ queryKey: ["me"], exact: true });
  clearLifeData(queryClient);
}

export function AuthProvider({ children }: { children: ReactNode }) {
  const [isAuthenticated, setIsAuthenticated] = useState(() => getToken() !== null);
  const queryClient = useQueryClient();

  // Fires when a background token refresh fails (refresh token itself
  // expired/invalid) — the client already cleared storage, so just flip
  // the flag and let RequireAuth send the user back to /login.
  // 野球人生的私人資料（記憶體裡的）在登出、換帳號、登入過期時一律清掉（BL07）。
// 同時丟掉上一個帳號的 ["me"]：否則同分頁改登 super_admin 時，["me"] 重抓完成前
// 會用舊的角色判斷而多發一次 GET /life/me（BL07 審查細節 3）。
  useEffect(
    () =>
      onAuthExpired(() => {
        clearAccountData(queryClient);
        setIsAuthenticated(false);
      }),
    [queryClient],
  );

  const login = useCallback(
    async (email: string, password: string) => {
      await apiLogin(email, password);
      clearAccountData(queryClient);
      setIsAuthenticated(true);
    },
    [queryClient],
  );

  const logout = useCallback(async () => {
    await apiLogout();
    clearAccountData(queryClient);
    setIsAuthenticated(false);
  }, [queryClient]);

  const markAuthenticated = useCallback(() => {
    clearAccountData(queryClient);
    setIsAuthenticated(true);
  }, [queryClient]);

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
