import React, { createContext, useCallback, useContext, useEffect, useState } from "react";

import {
  clearStoredTokens,
  fetchMeApi,
  getStoredAccessToken,
  getStoredRefreshToken,
  logoutApi,
  setStoredTokens,
  staffLoginApi,
  verifyCandidateOtpApi,
  verifyClientOtpApi,
  type AuthenticatedUser,
} from "@/lib/api";

interface AuthContextValue {
  user: AuthenticatedUser | null;
  loading: boolean;
  loginStaff: (payload: {
    email: string;
    password: string;
    company_slug?: string;
  }) => Promise<AuthenticatedUser>;
  verifyClientOtp: (payload: {
    company_slug: string;
    email: string;
    otp: string;
  }) => Promise<AuthenticatedUser>;
  verifyCandidateOtp: (payload: {
    company_slug: string;
    email: string;
    otp: string;
    consent_accepted: boolean;
  }) => Promise<AuthenticatedUser>;
  refreshUser: () => Promise<void>;
  logout: (options?: { skipRemote?: boolean }) => Promise<void>;
  hasPermission: (code: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<AuthenticatedUser | null>(null);
  const [loading, setLoading] = useState<boolean>(Boolean(getStoredAccessToken()));

  const refreshUser = useCallback(async () => {
    const token = getStoredAccessToken();
    if (!token) {
      setUser(null);
      setLoading(false);
      return;
    }
    try {
      const me = await fetchMeApi();
      setUser(me);
    } catch {
      clearStoredTokens();
      setUser(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void refreshUser();
  }, [refreshUser]);

  const loginStaff = useCallback(
    async (payload: { email: string; password: string; company_slug?: string }) => {
      const res = await staffLoginApi(payload);
      setStoredTokens(res.access, res.refresh);
      setUser(res.user);
      return res.user;
    },
    []
  );

  const verifyClientOtp = useCallback(
    async (payload: { company_slug: string; email: string; otp: string }) => {
      const res = await verifyClientOtpApi(payload);
      setStoredTokens(res.access, res.refresh);
      setUser(res.user);
      return res.user;
    },
    []
  );

  const verifyCandidateOtp = useCallback(
    async (payload: {
      company_slug: string;
      email: string;
      otp: string;
      consent_accepted: boolean;
    }) => {
      const res = await verifyCandidateOtpApi(payload);
      setStoredTokens(res.access, res.refresh);
      setUser(res.user);
      return res.user;
    },
    []
  );

  const logout = useCallback(async (options?: { skipRemote?: boolean }) => {
    const refresh = getStoredRefreshToken();
    if (refresh && !options?.skipRemote) {
      try {
        await logoutApi(refresh);
      } catch {
        // Proceed with local token cleanup even if server blacklist fails
      }
    }
    clearStoredTokens();
    setUser(null);
  }, []);

  const hasPermission = useCallback(
    (code: string) => {
      if (!user) return false;
      return Boolean(user.permissions?.[code]);
    },
    [user]
  );

  return (
    <AuthContext.Provider
      value={{
        user,
        loading,
        loginStaff,
        verifyClientOtp,
        verifyCandidateOtp,
        refreshUser,
        logout,
        hasPermission,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

// eslint-disable-next-line react-refresh/only-export-components
export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
