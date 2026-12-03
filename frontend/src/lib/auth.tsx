import { startAuthentication, startRegistration } from "@simplewebauthn/browser";
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";

import {
  beginPasskeyLoginApi,
  beginPasskeyRegisterApi,
  candidateLoginApi,
  candidateRegisterApi,
  clearStoredTokens,
  clientLoginApi,
  fetchMeApi,
  getStoredAccessToken,
  getStoredRefreshToken,
  logoutApi,
  setStoredTokens,
  setupCodeCompleteApi,
  staffLoginApi,
  verifyPasskeyLoginApi,
  verifyPasskeyRegisterApi,
  verifyTotpLoginApi,
  type AuthenticatedUser,
  type AuthTokenResponse,
  type PasskeyCredentialRecord,
} from "@/lib/api";

export interface LoginStepOutcome {
  completed: boolean;
  user?: AuthenticatedUser;
  mfaRequired?: boolean;
  mfaToken?: string;
  mfaMethods?: string[];
}

export interface AuthContextValue {
  user: AuthenticatedUser | null;
  loading: boolean;
  loginStaff: (payload: {
    email: string;
    password: string;
    company_slug?: string;
    totp_code?: string;
  }) => Promise<LoginStepOutcome>;
  loginClient: (payload: {
    company_slug: string;
    email: string;
    password: string;
    totp_code?: string;
  }) => Promise<LoginStepOutcome>;
  registerCandidate: (payload: {
    company_slug: string;
    email: string;
    full_name: string;
    phone?: string;
    password: string;
    consent_accepted: boolean;
  }) => Promise<AuthenticatedUser>;
  loginCandidate: (payload: {
    company_slug: string;
    email: string;
    password: string;
    totp_code?: string;
    consent_accepted?: boolean;
  }) => Promise<LoginStepOutcome>;
  completeSetupCode: (payload: {
    company_slug?: string;
    email: string;
    portal_scope: "staff" | "client" | "super_admin";
    setup_code: string;
    new_password: string;
  }) => Promise<AuthenticatedUser>;
  loginWithPasskey: (payload: {
    mfa_token?: string;
    email?: string;
    company_slug?: string;
    portal_scope?: "staff" | "client" | "candidate" | "super_admin";
    consent_accepted?: boolean;
  }) => Promise<AuthenticatedUser>;
  loginWithTotp: (payload: {
    mfa_token?: string;
    email?: string;
    company_slug?: string;
    portal_scope?: "staff" | "client" | "candidate" | "super_admin";
    code: string;
  }) => Promise<AuthenticatedUser>;
  registerPasskeyForCurrentUser: (deviceLabel?: string) => Promise<PasskeyCredentialRecord>;
  refreshUser: () => Promise<void>;
  logout: (options?: { skipRemote?: boolean }) => Promise<void>;
  hasPermission: (code: string) => boolean;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<AuthenticatedUser | null>(null);
  const [loading, setLoading] = useState<boolean>(true);

  const finalizeTokens = useCallback((res: AuthTokenResponse): LoginStepOutcome => {
    if (res.mfa_required || !res.access || !res.refresh || !res.user) {
      return {
        completed: false,
        mfaRequired: Boolean(res.mfa_required),
        mfaToken: res.mfa_token,
        mfaMethods: res.mfa_methods || [],
      };
    }
    setStoredTokens(res.access, res.refresh);
    setUser(res.user);
    return {
      completed: true,
      user: res.user,
      mfaRequired: false,
    };
  }, []);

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
    async (payload: {
      email: string;
      password: string;
      company_slug?: string;
      totp_code?: string;
    }) => {
      const res = await staffLoginApi(payload);
      return finalizeTokens(res);
    },
    [finalizeTokens]
  );

  const loginClient = useCallback(
    async (payload: {
      company_slug: string;
      email: string;
      password: string;
      totp_code?: string;
    }) => {
      const res = await clientLoginApi(payload);
      return finalizeTokens(res);
    },
    [finalizeTokens]
  );

  const registerCandidate = useCallback(
    async (payload: {
      company_slug: string;
      email: string;
      full_name: string;
      phone?: string;
      password: string;
      consent_accepted: boolean;
    }) => {
      const res = await candidateRegisterApi(payload);
      const outcome = finalizeTokens(res);
      if (!outcome.user) {
        throw new Error("Registration did not return a candidate session.");
      }
      return outcome.user;
    },
    [finalizeTokens]
  );

  const loginCandidate = useCallback(
    async (payload: {
      company_slug: string;
      email: string;
      password: string;
      totp_code?: string;
      consent_accepted?: boolean;
    }) => {
      const res = await candidateLoginApi(payload);
      return finalizeTokens(res);
    },
    [finalizeTokens]
  );

  const completeSetupCode = useCallback(
    async (payload: {
      company_slug?: string;
      email: string;
      portal_scope: "staff" | "client" | "super_admin";
      setup_code: string;
      new_password: string;
    }) => {
      const res = await setupCodeCompleteApi(payload);
      const outcome = finalizeTokens(res);
      if (!outcome.user) {
        throw new Error("Setup completion did not return an authenticated user.");
      }
      return outcome.user;
    },
    [finalizeTokens]
  );

  const loginWithPasskey = useCallback(
    async (payload: {
      mfa_token?: string;
      email?: string;
      company_slug?: string;
      portal_scope?: "staff" | "client" | "candidate" | "super_admin";
      consent_accepted?: boolean;
    }) => {
      const challenge = await beginPasskeyLoginApi({
        mfa_token: payload.mfa_token,
        email: payload.email,
        company_slug: payload.company_slug,
        portal_scope: payload.portal_scope,
      });
      const credential = await startAuthentication({ optionsJSON: challenge.options });
      const res = await verifyPasskeyLoginApi({
        challenge_id: challenge.challenge_id,
        credential,
        consent_accepted: payload.consent_accepted,
      });
      const outcome = finalizeTokens(res);
      if (!outcome.user) {
        throw new Error("Passkey verification did not return a user session.");
      }
      return outcome.user;
    },
    [finalizeTokens]
  );

  const loginWithTotp = useCallback(
    async (payload: {
      mfa_token?: string;
      email?: string;
      company_slug?: string;
      portal_scope?: "staff" | "client" | "candidate" | "super_admin";
      code: string;
    }) => {
      const res = await verifyTotpLoginApi(payload);
      const outcome = finalizeTokens(res);
      if (!outcome.user) {
        throw new Error("Authenticator verification did not return a user session.");
      }
      return outcome.user;
    },
    [finalizeTokens]
  );

  const registerPasskeyForCurrentUser = useCallback(
    async (deviceLabel = "Browser Passkey") => {
      const challenge = await beginPasskeyRegisterApi();
      const credential = await startRegistration({ optionsJSON: challenge.options });
      const created = await verifyPasskeyRegisterApi({
        challenge_id: challenge.challenge_id,
        credential,
        device_label: deviceLabel,
      });
      await refreshUser();
      return created;
    },
    [refreshUser]
  );

  const logout = useCallback(async (options?: { skipRemote?: boolean }) => {
    const refresh = getStoredRefreshToken();
    try {
      if (!options?.skipRemote && refresh) {
        await logoutApi(refresh);
      }
    } catch {
      // Session cleanup still proceeds locally if revocation fails.
    } finally {
      clearStoredTokens();
      setUser(null);
    }
  }, []);

  const hasPermission = useCallback(
    (code: string) => {
      if (!user) return false;
      if (user.portal_type === "super_admin") return true;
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
        loginClient,
        registerCandidate,
        loginCandidate,
        completeSetupCode,
        loginWithPasskey,
        loginWithTotp,
        registerPasskeyForCurrentUser,
        refreshUser,
        logout,
        hasPermission,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used inside AuthProvider");
  }
  return ctx;
}
