import axios, { type AxiosError, type InternalAxiosRequestConfig } from "axios";

export const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || "";

const ACCESS_TOKEN_KEY = "crm_access_token";
const REFRESH_TOKEN_KEY = "crm_refresh_token";

export function getStoredAccessToken(): string | null {
  return window.sessionStorage.getItem(ACCESS_TOKEN_KEY);
}

export function getStoredRefreshToken(): string | null {
  return window.sessionStorage.getItem(REFRESH_TOKEN_KEY);
}

export function setStoredTokens(access: string, refresh: string): void {
  window.sessionStorage.setItem(ACCESS_TOKEN_KEY, access);
  window.sessionStorage.setItem(REFRESH_TOKEN_KEY, refresh);
}

export function clearStoredTokens(): void {
  window.sessionStorage.removeItem(ACCESS_TOKEN_KEY);
  window.sessionStorage.removeItem(REFRESH_TOKEN_KEY);
}

export const apiClient = axios.create({
  baseURL: apiBaseUrl,
  timeout: 10000,
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = getStoredAccessToken();
  if (token && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  return config;
});

let refreshPromise: Promise<string | null> | null = null;

apiClient.interceptors.response.use(
  (response) => response,
  async (error: AxiosError) => {
    const original = error.config as (InternalAxiosRequestConfig & { _retry?: boolean }) | undefined;
    if (
      error.response?.status === 401 &&
      original &&
      !original._retry &&
      !original.url?.includes("/auth/")
    ) {
      original._retry = true;
      const refresh = getStoredRefreshToken();
      if (refresh) {
        try {
          refreshPromise =
            refreshPromise ||
            axios
              .post<{ access: string; refresh?: string }>(
                `${apiBaseUrl}/api/v1/auth/token/refresh/`,
                { refresh }
              )
              .then((res) => {
                setStoredTokens(res.data.access, res.data.refresh || refresh);
                return res.data.access;
              })
              .catch(() => {
                clearStoredTokens();
                return null;
              })
              .finally(() => {
                refreshPromise = null;
              });
          const newAccess = await refreshPromise;
          if (newAccess) {
            original.headers.Authorization = `Bearer ${newAccess}`;
            return apiClient(original);
          }
        } catch {
          clearStoredTokens();
        }
      }
    }
    return Promise.reject(error);
  }
);

export interface IntegrationStatus {
  name: string;
  category: string;
  configured_mode: string;
  effective_mode: "mock" | "sandbox" | "live";
  credentials_present: boolean;
  missing_env_vars: string[];
  notes: string;
}

export interface SystemStatusResponse {
  status: "ready" | "degraded" | "unavailable";
  phase: string;
  timestamp: string;
  database: {
    engine: string;
    is_mysql: boolean;
    fallback_active: boolean;
    reachable: boolean;
    error: string | null;
  };
  redis: {
    reachable: boolean;
    error: string | null;
  };
  celery: {
    always_eager: boolean;
    registered_ping_task: boolean;
  };
  ai_gateway: {
    effective_mode: string;
    shared_gateway_enforced: boolean;
    protected_attributes_filtered: string[];
  };
  integrations: IntegrationStatus[];
}

export interface CompanySummary {
  id: string;
  name: string;
  slug: string;
  company_type: "agency" | "employer";
  subscription_plan: string;
  subscription_status: string;
}

export interface AuthenticatedUser {
  id: string;
  email: string;
  full_name: string;
  portal_type: "staff" | "client" | "candidate" | "super_admin";
  department: string;
  phone_masked: string;
  is_active: boolean;
  company: CompanySummary | null;
  roles: string[];
  permissions: Record<string, "all" | "team" | "own" | "assigned">;
}

export interface AuthTokenResponse {
  access: string;
  refresh: string;
  portal_scope: "staff" | "client" | "candidate" | "super_admin";
  user: AuthenticatedUser;
}

export interface CompanySettingsPayload {
  timezone: string;
  blind_screening_default: boolean;
  recording_retention_days: number;
  offer_validity_days: number;
  proctoring_strike_action: "freeze" | "terminate";
  screening_weights_json: {
    skills: number;
    experience: number;
    projects: number;
    qualification: number;
    other_requirements: number;
  };
  updated_at?: string;
}

export interface CompanyDetail extends CompanySummary {
  marketplace_subscription_id: string | null;
  is_active: boolean;
  settings: CompanySettingsPayload;
  created_at: string;
}

export interface TenantUserRecord {
  id: string;
  email: string;
  full_name: string;
  portal_type: "staff" | "client" | "candidate";
  department: string;
  phone_masked: string;
  is_active: boolean;
  roles: string[];
  created_at: string;
}

export interface PermissionCatalogItem {
  id: string;
  module: string;
  action: string;
  code: string;
  description: string;
}

export interface RolePermissionEntry {
  id: string;
  permission_id: string;
  permission_code: string;
  module: string;
  action: string;
  scope: "all" | "team" | "own" | "assigned";
}

export interface RoleRecord {
  id: string;
  name: string;
  is_system: boolean;
  description: string;
  permissions: RolePermissionEntry[];
  created_at: string;
}

export interface MessageTemplateRecord {
  id: string;
  channel: "email" | "sms" | "whatsapp";
  code: string;
  name: string;
  language: "en" | "ta" | "hi";
  subject: string;
  body: string;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface NotificationRecord {
  id: string;
  portal_scope: string;
  title: string;
  message: string;
  channel: string;
  is_read: boolean;
  read_at: string | null;
  created_at: string;
}

export interface AuditLogRecord {
  id: string;
  company_id: string | null;
  actor_email: string;
  actor_role: string;
  portal_scope: string;
  action: string;
  module: string;
  target_type: string;
  target_id: string;
  reason: string;
  metadata_json: Record<string, unknown>;
  ip_address: string | null;
  created_at: string;
}

export interface ConsentRecord {
  id: string;
  consent_type: "data_use" | "recording" | "proctoring";
  accepted: boolean;
  policy_version: string;
  created_at: string;
}

export interface PortalSummaryResponse {
  portal_scope: "client" | "candidate";
  user: AuthenticatedUser;
  company: CompanySummary;
  consents?: ConsentRecord[];
  phase_note: string;
}

export async function fetchSystemStatus(): Promise<SystemStatusResponse> {
  const response = await apiClient.get<SystemStatusResponse>("/api/v1/system/status/");
  return response.data;
}

export async function staffLoginApi(payload: {
  email: string;
  password: string;
  company_slug?: string;
}): Promise<AuthTokenResponse> {
  const res = await apiClient.post<AuthTokenResponse>("/api/v1/auth/staff/login/", payload);
  return res.data;
}

export async function fetchMeApi(): Promise<AuthenticatedUser> {
  const res = await apiClient.get<AuthenticatedUser>("/api/v1/auth/me/");
  return res.data;
}

export async function logoutApi(refresh: string): Promise<void> {
  await apiClient.post("/api/v1/auth/logout/", { refresh });
}

export async function requestClientOtpApi(payload: {
  company_slug: string;
  email: string;
}): Promise<{ detail: string; expires_in_seconds: number }> {
  const res = await apiClient.post("/api/v1/auth/client/otp/request/", payload);
  return res.data;
}

export async function verifyClientOtpApi(payload: {
  company_slug: string;
  email: string;
  otp: string;
}): Promise<AuthTokenResponse> {
  const res = await apiClient.post<AuthTokenResponse>("/api/v1/auth/client/otp/verify/", payload);
  return res.data;
}

export async function requestCandidateOtpApi(payload: {
  company_slug: string;
  email: string;
  full_name?: string;
  phone?: string;
}): Promise<{ detail: string; expires_in_seconds: number }> {
  const res = await apiClient.post("/api/v1/auth/candidate/otp/request/", payload);
  return res.data;
}

export async function verifyCandidateOtpApi(payload: {
  company_slug: string;
  email: string;
  otp: string;
  consent_accepted: boolean;
}): Promise<AuthTokenResponse> {
  const res = await apiClient.post<AuthTokenResponse>(
    "/api/v1/auth/candidate/otp/verify/",
    payload
  );
  return res.data;
}

export async function fetchCompanyDetailApi(): Promise<CompanyDetail> {
  const res = await apiClient.get<CompanyDetail>("/api/v1/company/");
  return res.data;
}

export async function updateCompanyDetailApi(payload: {
  name?: string;
  company_type?: "agency" | "employer";
  settings?: Partial<CompanySettingsPayload>;
}): Promise<CompanyDetail> {
  const res = await apiClient.patch<CompanyDetail>("/api/v1/company/", payload);
  return res.data;
}

export async function fetchUsersApi(): Promise<TenantUserRecord[]> {
  const res = await apiClient.get<TenantUserRecord[]>("/api/v1/users/");
  return res.data;
}

export async function createUserApi(payload: {
  email: string;
  full_name: string;
  portal_type: "staff" | "client" | "candidate";
  password?: string;
  phone?: string;
  department?: string;
  role_ids: string[];
}): Promise<TenantUserRecord> {
  const res = await apiClient.post<TenantUserRecord>("/api/v1/users/", payload);
  return res.data;
}

export async function deactivateUserApi(userId: string): Promise<void> {
  await apiClient.delete(`/api/v1/users/${userId}/`);
}

export async function fetchPermissionCatalogApi(): Promise<PermissionCatalogItem[]> {
  const res = await apiClient.get<PermissionCatalogItem[]>("/api/v1/rbac/permissions/");
  return res.data;
}

export async function fetchRolesApi(): Promise<RoleRecord[]> {
  const res = await apiClient.get<RoleRecord[]>("/api/v1/rbac/roles/");
  return res.data;
}

export async function updateRolePermissionsApi(
  roleId: string,
  payload: {
    reason: string;
    assignments: { permission_code: string; scope: "all" | "team" | "own" | "assigned" }[];
  }
): Promise<RoleRecord> {
  const res = await apiClient.put<RoleRecord>(
    `/api/v1/rbac/roles/${roleId}/permissions/`,
    payload
  );
  return res.data;
}

export async function fetchTemplatesApi(params?: {
  channel?: string;
  language?: string;
}): Promise<MessageTemplateRecord[]> {
  const res = await apiClient.get<MessageTemplateRecord[]>("/api/v1/templates/", { params });
  return res.data;
}

export async function createTemplateApi(payload: {
  channel: "email" | "sms" | "whatsapp";
  code: string;
  name: string;
  language: "en" | "ta" | "hi";
  subject: string;
  body: string;
}): Promise<MessageTemplateRecord> {
  const res = await apiClient.post<MessageTemplateRecord>("/api/v1/templates/", payload);
  return res.data;
}

export async function deleteTemplateApi(templateId: string): Promise<void> {
  await apiClient.delete(`/api/v1/templates/${templateId}/`);
}

export async function fetchNotificationsApi(): Promise<NotificationRecord[]> {
  const res = await apiClient.get<NotificationRecord[]>("/api/v1/notifications/");
  return res.data;
}

export async function markNotificationReadApi(id: string): Promise<NotificationRecord> {
  const res = await apiClient.post<NotificationRecord>(`/api/v1/notifications/${id}/read/`);
  return res.data;
}

export async function fetchAuditLogsApi(params?: {
  module?: string;
  action?: string;
  actor_email?: string;
}): Promise<AuditLogRecord[]> {
  const res = await apiClient.get<AuditLogRecord[]>("/api/v1/audit-logs/", { params });
  return res.data;
}

export async function downloadAuditCsvApi(): Promise<Blob> {
  const res = await apiClient.get<Blob>("/api/v1/audit-logs/export/", {
    responseType: "blob",
  });
  return res.data;
}

export async function fetchClientPortalSummaryApi(): Promise<PortalSummaryResponse> {
  const res = await apiClient.get<PortalSummaryResponse>("/api/v1/client/portal/summary/");
  return res.data;
}

export async function fetchCandidatePortalSummaryApi(): Promise<PortalSummaryResponse> {
  const res = await apiClient.get<PortalSummaryResponse>("/api/v1/candidate/portal/summary/");
  return res.data;
}

export async function submitCandidateConsentApi(payload: {
  consent_type: "data_use" | "recording" | "proctoring";
  accepted: boolean;
}): Promise<ConsentRecord> {
  const res = await apiClient.post<ConsentRecord>("/api/v1/candidate/portal/summary/", payload);
  return res.data;
}
