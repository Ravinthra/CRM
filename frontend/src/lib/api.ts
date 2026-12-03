import type {
  PublicKeyCredentialCreationOptionsJSON,
  PublicKeyCredentialRequestOptionsJSON,
} from "@simplewebauthn/browser";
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
  timeout: 30000,
  headers: {
    "Content-Type": "application/json",
  },
});

apiClient.interceptors.request.use((config: InternalAxiosRequestConfig) => {
  const token = getStoredAccessToken();
  if (token && !config.headers.Authorization) {
    config.headers.Authorization = `Bearer ${token}`;
  }
  if (config.data instanceof FormData) {
    delete config.headers["Content-Type"];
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
    vendor?: string;
    is_postgres?: boolean;
    is_mysql: boolean;
    fallback_active: boolean;
    reachable: boolean;
    error: string | null;
  };
  scheduler: {
    mode: string;
    job_secret_configured: boolean;
    scheduled_jobs: string[];
  };
  providers: {
    ai_provider: string;
    speech_provider: string;
    file_storage: string;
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
  totp_enabled?: boolean;
  passkey_count?: number;
  mfa_enrolled?: boolean;
  is_active: boolean;
  company: CompanySummary | null;
  roles: string[];
  permissions: Record<string, "all" | "team" | "own" | "assigned">;
}

export interface AuthTokenResponse {
  access?: string;
  refresh?: string;
  portal_scope: "staff" | "client" | "candidate" | "super_admin";
  user?: AuthenticatedUser;
  mfa_required?: boolean;
  mfa_token?: string;
  mfa_methods?: string[];
}

export interface SetupHandoffRecord {
  setup_code: string;
  expires_at: string;
  expires_in_hours: number;
  qr_data_uri: string;
  portal_scope: "staff" | "client" | "super_admin";
  company_slug: string;
}

export interface PasskeyCredentialRecord {
  id: string;
  device_label: string;
  transports_json: string[];
  last_used_at: string | null;
  created_at: string;
}

export interface TotpSetupResponse {
  provisioning_uri: string;
  qr_data_uri: string;
  manual_secret: string;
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
  totp_enabled?: boolean;
  passkey_count?: number;
  is_active: boolean;
  roles: string[];
  created_at: string;
  setup_handoff?: SetupHandoffRecord | null;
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
  channel: "email" | "whatsapp";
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
  totp_code?: string;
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

export async function clientLoginApi(payload: {
  company_slug: string;
  email: string;
  password: string;
  totp_code?: string;
}): Promise<AuthTokenResponse> {
  const res = await apiClient.post<AuthTokenResponse>("/api/v1/auth/client/login/", payload);
  return res.data;
}

export async function candidateRegisterApi(payload: {
  company_slug: string;
  email: string;
  full_name: string;
  phone?: string;
  password: string;
  consent_accepted: boolean;
}): Promise<AuthTokenResponse> {
  const res = await apiClient.post<AuthTokenResponse>("/api/v1/auth/candidate/register/", payload);
  return res.data;
}

export async function candidateLoginApi(payload: {
  company_slug: string;
  email: string;
  password: string;
  totp_code?: string;
  consent_accepted?: boolean;
}): Promise<AuthTokenResponse> {
  const res = await apiClient.post<AuthTokenResponse>("/api/v1/auth/candidate/login/", payload);
  return res.data;
}

export async function setupCodeCompleteApi(payload: {
  company_slug?: string;
  email: string;
  portal_scope: "staff" | "client" | "super_admin";
  setup_code: string;
  new_password: string;
}): Promise<AuthTokenResponse> {
  const res = await apiClient.post<AuthTokenResponse>("/api/v1/auth/setup/complete/", payload);
  return res.data;
}

export async function fetchPasskeysApi(): Promise<PasskeyCredentialRecord[]> {
  const res = await apiClient.get<PasskeyCredentialRecord[]>("/api/v1/auth/passkey/list/");
  return res.data;
}

export async function deletePasskeyApi(passkeyId: string): Promise<void> {
  await apiClient.delete(`/api/v1/auth/passkey/${passkeyId}/`);
}

export async function beginPasskeyRegisterApi(): Promise<{
  challenge_id: string;
  options: PublicKeyCredentialCreationOptionsJSON;
}> {
  const res = await apiClient.post("/api/v1/auth/passkey/register/options/", {});
  return res.data;
}

export async function verifyPasskeyRegisterApi(payload: {
  challenge_id: string;
  credential: unknown;
  device_label?: string;
}): Promise<PasskeyCredentialRecord> {
  const res = await apiClient.post<PasskeyCredentialRecord>(
    "/api/v1/auth/passkey/register/verify/",
    payload
  );
  return res.data;
}

export async function beginPasskeyLoginApi(payload: {
  mfa_token?: string;
  email?: string;
  company_slug?: string;
  portal_scope?: "staff" | "client" | "candidate" | "super_admin";
}): Promise<{
  challenge_id: string;
  options: PublicKeyCredentialRequestOptionsJSON;
}> {
  const res = await apiClient.post("/api/v1/auth/passkey/login/options/", payload);
  return res.data;
}

export async function verifyPasskeyLoginApi(payload: {
  challenge_id: string;
  credential: unknown;
  consent_accepted?: boolean;
}): Promise<AuthTokenResponse> {
  const res = await apiClient.post<AuthTokenResponse>("/api/v1/auth/passkey/login/verify/", payload);
  return res.data;
}

export async function beginTotpSetupApi(): Promise<TotpSetupResponse> {
  const res = await apiClient.post<TotpSetupResponse>("/api/v1/auth/totp/setup/", {});
  return res.data;
}

export async function confirmTotpSetupApi(payload: {
  code: string;
}): Promise<{ detail: string; totp_enabled: boolean }> {
  const res = await apiClient.post("/api/v1/auth/totp/confirm/", payload);
  return res.data;
}

export async function verifyTotpLoginApi(payload: {
  mfa_token?: string;
  email?: string;
  company_slug?: string;
  portal_scope?: "staff" | "client" | "candidate" | "super_admin";
  code: string;
}): Promise<AuthTokenResponse> {
  const res = await apiClient.post<AuthTokenResponse>("/api/v1/auth/totp/login/verify/", payload);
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
  issue_setup_code?: boolean;
  phone?: string;
  department?: string;
  role_ids: string[];
}): Promise<TenantUserRecord> {
  const res = await apiClient.post<TenantUserRecord>("/api/v1/users/", payload);
  return res.data;
}

export async function issueUserSetupCodeApi(userId: string): Promise<{
  user_id: string;
  email: string;
  portal_type: string;
  setup_handoff: SetupHandoffRecord;
}> {
  const res = await apiClient.post(`/api/v1/users/${userId}/setup-code/`, {});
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
  channel: "email" | "whatsapp";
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

// ---------------- Phase 2: M2 Jobs, Applications, Career Pages & Portals ----------------

export type JobStatusValue =
  | "draft"
  | "pending_approval"
  | "open"
  | "on_hold"
  | "closed_filled"
  | "closed_cancelled";

export type JobRoundTypeValue =
  | "screening"
  | "aptitude"
  | "ai_round_1"
  | "round_2_practical"
  | "client_review"
  | "hr_interview";

export interface JobRoundRecord {
  id: string;
  round_number: number;
  round_type: JobRoundTypeValue;
  name: string;
  pass_mark: number;
  duration_minutes: number;
  is_required: boolean;
}

export interface JobStatusHistoryRecord {
  id: string;
  from_status: string;
  to_status: string;
  changed_by_email: string;
  reason: string;
  created_at: string;
}

export interface JobRecord {
  id: string;
  title: string;
  slug: string;
  department: string;
  description: string;
  skills_json: string[];
  min_experience_years: number;
  max_experience_years: number;
  qualification: string;
  salary_min_inr: number;
  salary_max_inr: number;
  location: string;
  openings_count: number;
  is_agency_job: boolean;
  blind_screening_enabled: boolean;
  screening_weights_json: {
    skills: number;
    experience: number;
    projects: number;
    qualification: number;
    other_requirements: number;
  };
  screening_cutoff_score: number;
  status: JobStatusValue;
  publish_to_career_page: boolean;
  publish_to_job_feeds: boolean;
  publish_to_whatsapp: boolean;
  created_by_email: string;
  approved_by_email: string;
  approved_at: string | null;
  published_at: string | null;
  applications_count: number;
  rounds: JobRoundRecord[];
  status_history: JobStatusHistoryRecord[];
  created_at: string;
  updated_at: string;
}

export interface JobCreatePayload {
  title: string;
  department?: string;
  description: string;
  skills_json?: string[];
  min_experience_years?: number;
  max_experience_years?: number;
  qualification?: string;
  salary_min_inr?: number;
  salary_max_inr?: number;
  location: string;
  openings_count?: number;
  is_agency_job?: boolean;
  blind_screening_enabled?: boolean;
  screening_cutoff_score?: number;
  publish_to_career_page?: boolean;
  publish_to_job_feeds?: boolean;
  publish_to_whatsapp?: boolean;
  rounds?: {
    round_number?: number;
    round_type: JobRoundTypeValue;
    name: string;
    pass_mark: number;
    duration_minutes: number;
    is_required?: boolean;
  }[];
}

export interface JobSourceRecord {
  id: string;
  code: string;
  name: string;
  source_type: string;
  cost_amount_inr: number;
  is_active: boolean;
  created_at: string;
}

export interface PublicJobRecord {
  id: string;
  title: string;
  slug: string;
  department: string;
  description: string;
  skills_json: string[];
  min_experience_years: number;
  max_experience_years: number;
  qualification: string;
  salary_min_inr: number;
  salary_max_inr: number;
  location: string;
  openings_count: number;
  published_at: string | null;
  company_name: string;
  company_slug: string;
  rounds: JobRoundRecord[];
}

export interface ApplicationStatusHistoryRecord {
  id: string;
  from_status: string;
  to_status: string;
  changed_by_email: string;
  reason: string;
  created_at: string;
}

export interface ApplicationRecord {
  id: string;
  job_id: string;
  job_title: string;
  job_slug: string;
  candidate_id: string;
  candidate_name: string;
  candidate_email: string;
  candidate_phone_masked: string;
  blind_redacted?: boolean;
  source_code: string;
  status: string;
  duplicate_detected: boolean;
  duplicate_match_reason: string;
  referral_name: string;
  notes: string;
  has_cv: boolean;
  cv_original_filename: string;
  cv_size_bytes: number;
  consent_accepted: boolean;
  screening_score?: number | null;
  screening_outcome?: string | null;
  fake_cv_flagged?: boolean;
  status_history: ApplicationStatusHistoryRecord[];
  created_at: string;
  updated_at: string;
}

export interface CandidateSkillRecord {
  id: string;
  name: string;
  normalized_name: string;
  proficiency: string;
  years_experience: number | null;
  source: string;
  is_verified: boolean;
}

export interface TalentPoolEntryRecord {
  id: string;
  candidate_id: string;
  category: string;
  tags_json: string[];
  notes: string;
  is_active: boolean;
  added_by_email: string;
  created_at: string;
}

export interface CandidateListRecord {
  id: string;
  full_name: string;
  email: string;
  phone_masked: string;
  primary_source_code: string;
  location: string;
  total_experience_years: number;
  current_role: string;
  highest_qualification: string;
  is_talent_pool: boolean;
  skills: string[];
  applications_count: number;
  blind_redacted: boolean;
  created_at: string;
}

export interface CandidateDetailRecord {
  id: string;
  full_name: string;
  email: string;
  phone_masked: string;
  primary_source_code: string;
  location: string;
  total_experience_years: number;
  current_role: string;
  current_company: string;
  highest_qualification: string;
  college_name: string;
  expected_ctc_inr: number | null;
  notice_period_days: number | null;
  summary: string;
  projects_json: string[];
  work_history_json: { line: string; start: string; end: string }[];
  parsed_cv_source: string;
  parsed_cv_at: string | null;
  is_talent_pool: boolean;
  blind_redacted: boolean;
  skills: CandidateSkillRecord[];
  talent_pool_entries: TalentPoolEntryRecord[];
  applications: {
    id: string;
    job_id: string;
    job_title: string;
    status: string;
    duplicate_detected: boolean;
    duplicate_match_reason: string;
    source_code: string;
    screening_score: number | null;
    screening_outcome: string | null;
    created_at: string;
  }[];
  created_at: string;
  updated_at: string;
}

export interface BulkUploadResultResponse {
  created_count: number;
  duplicate_linked_count: number;
  skipped_count: number;
  results: {
    filename: string;
    status: "created" | "duplicate_same_job" | "rejected";
    application_id?: string;
    candidate_id?: string;
    duplicate_detected?: boolean;
    detail?: string;
  }[];
}

export interface EmailIngestionRecord {
  id: string;
  message_id: string;
  sender_email: string;
  subject: string;
  job_id: string | null;
  application_id: string | null;
  status: string;
  error_message: string;
  created_at: string;
}

export async function fetchJobsApi(status?: string): Promise<JobRecord[]> {
  const res = await apiClient.get<JobRecord[]>("/api/v1/jobs/", {
    params: status ? { status } : undefined,
  });
  return res.data;
}

export async function fetchJobDetailApi(jobId: string): Promise<JobRecord> {
  const res = await apiClient.get<JobRecord>(`/api/v1/jobs/${jobId}/`);
  return res.data;
}

export async function createJobApi(payload: JobCreatePayload): Promise<JobRecord> {
  const res = await apiClient.post<JobRecord>("/api/v1/jobs/", payload);
  return res.data;
}

export async function submitJobForApprovalApi(jobId: string, reason: string): Promise<JobRecord> {
  const res = await apiClient.post<JobRecord>(`/api/v1/jobs/${jobId}/submit-approval/`, { reason });
  return res.data;
}

export async function approveJobApi(jobId: string, reason: string): Promise<JobRecord> {
  const res = await apiClient.post<JobRecord>(`/api/v1/jobs/${jobId}/approve/`, { reason });
  return res.data;
}

export async function updateJobStatusApi(
  jobId: string,
  status: JobStatusValue,
  reason: string
): Promise<JobRecord> {
  const res = await apiClient.post<JobRecord>(`/api/v1/jobs/${jobId}/status/`, { status, reason });
  return res.data;
}

export async function fetchJobSourcesApi(): Promise<JobSourceRecord[]> {
  const res = await apiClient.get<JobSourceRecord[]>("/api/v1/jobs/sources/");
  return res.data;
}

export async function fetchJobApplicationsApi(jobId: string): Promise<ApplicationRecord[]> {
  const res = await apiClient.get<ApplicationRecord[]>(`/api/v1/jobs/${jobId}/applications/`);
  return res.data;
}

export async function submitReferralApplicationApi(
  jobId: string,
  formData: FormData
): Promise<ApplicationRecord> {
  const res = await apiClient.post<ApplicationRecord>(
    `/api/v1/jobs/${jobId}/applications/referral/`,
    formData
  );
  return res.data;
}

export async function bulkUploadJobCvsApi(
  jobId: string,
  formData: FormData
): Promise<BulkUploadResultResponse> {
  const res = await apiClient.post<BulkUploadResultResponse>(
    `/api/v1/jobs/${jobId}/applications/bulk-upload/`,
    formData
  );
  return res.data;
}

export async function ingestApplicationEmailApi(payload: {
  message_id: string;
  sender_email: string;
  sender_name?: string;
  subject: string;
  phone?: string;
  job_slug?: string;
}): Promise<EmailIngestionRecord> {
  const res = await apiClient.post<EmailIngestionRecord>("/api/v1/jobs/ingest/email/", payload);
  return res.data;
}

export async function fetchCompanyApplicationsApi(status?: string): Promise<ApplicationRecord[]> {
  const res = await apiClient.get<ApplicationRecord[]>("/api/v1/applications/", {
    params: status ? { status } : undefined,
  });
  return res.data;
}

export async function updateApplicationStatusApi(
  applicationId: string,
  status: string,
  reason: string
): Promise<ApplicationRecord> {
  const res = await apiClient.patch<ApplicationRecord>(
    `/api/v1/applications/${applicationId}/status/`,
    { status, reason }
  );
  return res.data;
}

export async function issueCvDownloadLinkApi(
  applicationId: string
): Promise<{ download_url: string; expires_in_seconds: number }> {
  const res = await apiClient.get<{ download_url: string; expires_in_seconds: number }>(
    `/api/v1/applications/${applicationId}/cv/`,
    { params: { issue_link: "true" } }
  );
  return res.data;
}

export async function downloadPrivateCvBlobApi(
  applicationId: string,
  token?: string
): Promise<Blob> {
  const res = await apiClient.get<Blob>(`/api/v1/applications/${applicationId}/cv/`, {
    params: token ? { token } : undefined,
    responseType: "blob",
  });
  return res.data;
}

export async function fetchCandidatesListApi(): Promise<CandidateListRecord[]> {
  const res = await apiClient.get<CandidateListRecord[]>("/api/v1/candidates/");
  return res.data;
}

export async function fetchCandidateDetailApi(
  candidateId: string
): Promise<CandidateDetailRecord> {
  const res = await apiClient.get<CandidateDetailRecord>(`/api/v1/candidates/${candidateId}/`);
  return res.data;
}

export async function fetchPublicCareerJobsApi(companySlug: string): Promise<PublicJobRecord[]> {
  const res = await apiClient.get<PublicJobRecord[]>(`/api/v1/careers/${companySlug}/jobs/`);
  return res.data;
}

export async function fetchPublicCareerJobDetailApi(
  companySlug: string,
  jobSlug: string
): Promise<PublicJobRecord> {
  const res = await apiClient.get<PublicJobRecord>(
    `/api/v1/careers/${companySlug}/jobs/${jobSlug}/`
  );
  return res.data;
}

export async function applyPublicCareerJobApi(
  companySlug: string,
  jobSlug: string,
  formData: FormData
): Promise<ApplicationRecord> {
  const res = await apiClient.post<ApplicationRecord>(
    `/api/v1/careers/${companySlug}/jobs/${jobSlug}/apply/`,
    formData
  );
  return res.data;
}

export async function fetchClientPortalJobsApi(): Promise<JobRecord[]> {
  const res = await apiClient.get<JobRecord[]>("/api/v1/client/jobs/");
  return res.data;
}

export async function approveClientPortalJobApi(
  jobId: string,
  reason: string
): Promise<JobRecord> {
  const res = await apiClient.post<JobRecord>(`/api/v1/client/jobs/${jobId}/approve/`, { reason });
  return res.data;
}

export async function fetchCandidatePortalApplicationsApi(): Promise<ApplicationRecord[]> {
  const res = await apiClient.get<ApplicationRecord[]>("/api/v1/candidate/portal/applications/");
  return res.data;
}

// ---------------- Phase 3: M3 Candidates, Timeline, Talent Pool & AI Screening ----------------

export type ScreeningOutcomeValue =
  | "shortlisted"
  | "recruiter_review"
  | "not_qualified"
  | "rejected";

export interface CandidateTimelineEvent {
  timestamp: string;
  event_type: string;
  title: string;
  details: string;
}

export interface CandidateTimelineResponse {
  candidate_id: string;
  candidate_name: string;
  blind_redacted: boolean;
  events: CandidateTimelineEvent[];
}

export interface ScreeningFlagRecord {
  flag_type: string;
  severity: string;
  details: string;
}

export interface ScreeningResultRecord {
  id: string;
  job_id: string;
  job_title: string;
  blind_screening_enabled: boolean;
  blind_redacted: boolean;
  application_id: string;
  application_status: string;
  candidate_id: string;
  candidate_name: string;
  candidate_email: string;
  candidate_phone_masked: string;
  college_name: string;
  candidate_experience_years: number;
  candidate_qualification: string;
  model_version: string;
  match_score: number;
  component_scores_json: {
    scores?: Record<string, number>;
    weights?: Record<string, number>;
    semantic_similarity?: number;
  };
  matched_skills_json: string[];
  missing_skills_json: string[];
  experience_gap_years: number;
  evidence_lines_json: { line_no: number | null; text: string }[];
  reason_summary: string;
  recommended_outcome: ScreeningOutcomeValue;
  final_outcome: ScreeningOutcomeValue;
  fake_cv_flagged: boolean;
  fake_cv_flags_json: ScreeningFlagRecord[];
  similarity_score: number;
  similarity_matched_application_id: string | null;
  overridden_by_email: string;
  override_reason: string;
  overridden_at: string | null;
  screened_at: string;
}

export interface AIEvaluationRecord {
  id: string;
  module: string;
  operation: string;
  target_type: string;
  target_id: string;
  adapter_mode: string;
  model_version: string;
  prompt_version: string;
  score: number | null;
  reason: string;
  prompt_tokens: number;
  completion_tokens: number;
  estimated_cost_inr: string;
  status: string;
  created_at: string;
}

export async function fetchCandidatesFilteredApi(params?: {
  search?: string;
  skill?: string;
  talent_pool?: boolean;
}): Promise<CandidateListRecord[]> {
  const res = await apiClient.get<CandidateListRecord[]>("/api/v1/candidates/", { params });
  return res.data;
}

export async function updateCandidateProfileApi(
  candidateId: string,
  payload: {
    location?: string;
    total_experience_years?: number;
    current_role?: string;
    current_company?: string;
    highest_qualification?: string;
    expected_ctc_inr?: number | null;
    notice_period_days?: number | null;
    summary?: string;
    skills?: string[];
  }
): Promise<CandidateDetailRecord> {
  const res = await apiClient.patch<CandidateDetailRecord>(
    `/api/v1/candidates/${candidateId}/`,
    payload
  );
  return res.data;
}

export async function fetchCandidateTimelineApi(
  candidateId: string
): Promise<CandidateTimelineResponse> {
  const res = await apiClient.get<CandidateTimelineResponse>(
    `/api/v1/candidates/${candidateId}/timeline/`
  );
  return res.data;
}

export async function fetchTalentPoolApi(): Promise<CandidateListRecord[]> {
  const res = await apiClient.get<CandidateListRecord[]>("/api/v1/candidates/talent-pool/");
  return res.data;
}

export async function addCandidateToTalentPoolApi(
  candidateId: string,
  payload: { category?: string; tags_json?: string[]; notes?: string }
): Promise<TalentPoolEntryRecord> {
  const res = await apiClient.post<TalentPoolEntryRecord>(
    `/api/v1/candidates/${candidateId}/talent-pool/`,
    payload
  );
  return res.data;
}

export async function removeCandidateFromTalentPoolApi(
  candidateId: string
): Promise<{ is_talent_pool: boolean }> {
  const res = await apiClient.delete<{ is_talent_pool: boolean }>(
    `/api/v1/candidates/${candidateId}/talent-pool/`
  );
  return res.data;
}

export async function screenApplicationApi(applicationId: string): Promise<ScreeningResultRecord> {
  const res = await apiClient.post<ScreeningResultRecord>(
    `/api/v1/applications/${applicationId}/screen/`
  );
  return res.data;
}

export async function screenJobBatchApi(jobId: string): Promise<ScreeningResultRecord[]> {
  const res = await apiClient.post<ScreeningResultRecord[]>(`/api/v1/jobs/${jobId}/screen-all/`);
  return res.data;
}

export async function fetchJobScreeningApi(
  jobId: string,
  params?: { outcome?: string; flagged_only?: boolean }
): Promise<ScreeningResultRecord[]> {
  const res = await apiClient.get<ScreeningResultRecord[]>(`/api/v1/jobs/${jobId}/screening/`, {
    params,
  });
  return res.data;
}

export async function compareJobScreeningApi(
  jobId: string,
  ids: string[]
): Promise<ScreeningResultRecord[]> {
  const res = await apiClient.get<ScreeningResultRecord[]>(
    `/api/v1/jobs/${jobId}/screening/compare/`,
    { params: { ids: ids.join(",") } }
  );
  return res.data;
}

export async function fetchFlaggedScreeningApi(): Promise<ScreeningResultRecord[]> {
  const res = await apiClient.get<ScreeningResultRecord[]>("/api/v1/screening/flagged/");
  return res.data;
}

export async function overrideScreeningApi(
  screeningId: string,
  payload: { target_outcome: ScreeningOutcomeValue; reason: string }
): Promise<ScreeningResultRecord> {
  const res = await apiClient.post<ScreeningResultRecord>(
    `/api/v1/screening/${screeningId}/override/`,
    payload
  );
  return res.data;
}

export async function fetchAiEvaluationsApi(params?: {
  module?: string;
  target_id?: string;
}): Promise<AIEvaluationRecord[]> {
  const res = await apiClient.get<AIEvaluationRecord[]>("/api/v1/ai-evaluations/", { params });
  return res.data;
}

// ---------------- Phase 4: Web & WhatsApp Chatbot + Localized Messaging ----------------

export type ChatbotLanguageValue = "en" | "ta" | "hi";
export type ChatbotChannelValue = "web" | "whatsapp";

export type ChatbotStateValue =
  | "greeting"
  | "collect_identity"
  | "collect_education"
  | "collect_experience"
  | "collect_role"
  | "collect_skills"
  | "collect_projects"
  | "collect_expected_salary"
  | "collect_notice_period"
  | "collect_availability"
  | "collect_cv"
  | "completed"
  | "handoff";

export interface ChatbotMessageRecord {
  id: string;
  sender: "bot" | "candidate" | "recruiter";
  language: ChatbotLanguageValue;
  intent: string;
  text: string;
  created_at: string;
}

export interface ChatbotSessionRecord {
  id: string;
  company_slug: string;
  company_name: string;
  job_id: string | null;
  job_slug: string;
  job_title: string;
  candidate_id: string | null;
  application_id: string | null;
  channel: ChatbotChannelValue;
  language: ChatbotLanguageValue;
  identity_verified: boolean;
  state: ChatbotStateValue;
  collected_data_json: Record<string, unknown>;
  preferred_slot_note: string;
  handoff_requested: boolean;
  handoff_reason: string;
  handoff_resolved: boolean;
  messages: ChatbotMessageRecord[];
  created_at: string;
  updated_at: string;
}

export interface ChatbotTurnResponse {
  session: ChatbotSessionRecord;
  reply: string;
  screening: ScreeningResultRecord | null;
}

export interface MessageDispatchLogRecord {
  id: string;
  channel: string;
  recipient_masked: string;
  template_code: string;
  mode: string;
  status: string;
  error_message: string;
  created_at: string;
}

export async function startPublicChatbotSessionApi(
  companySlug: string,
  payload: { job_slug?: string; language?: ChatbotLanguageValue } = {}
): Promise<ChatbotSessionRecord> {
  const res = await apiClient.post<ChatbotSessionRecord>(
    `/api/v1/chatbot/${companySlug}/sessions/`,
    payload
  );
  return res.data;
}

export async function fetchPublicChatbotSessionApi(
  companySlug: string,
  sessionId: string
): Promise<ChatbotSessionRecord> {
  const res = await apiClient.get<ChatbotSessionRecord>(
    `/api/v1/chatbot/${companySlug}/sessions/${sessionId}/`
  );
  return res.data;
}

export async function sendPublicChatbotMessageApi(
  companySlug: string,
  sessionId: string,
  payload:
    | FormData
    | {
        text?: string;
        language?: ChatbotLanguageValue;
        intent?: string;
        identity_payload?: {
          full_name: string;
          email: string;
          phone: string;
          consent_accepted: boolean;
        };
      }
): Promise<ChatbotTurnResponse> {
  const res = await apiClient.post<ChatbotTurnResponse>(
    `/api/v1/chatbot/${companySlug}/sessions/${sessionId}/messages/`,
    payload
  );
  return res.data;
}

export async function fetchStaffChatbotSessionsApi(params?: {
  handoff_only?: boolean;
  channel?: string;
  language?: string;
}): Promise<ChatbotSessionRecord[]> {
  const res = await apiClient.get<ChatbotSessionRecord[]>("/api/v1/chatbot/sessions/", {
    params,
  });
  return res.data;
}

export async function replyStaffChatbotSessionApi(
  sessionId: string,
  payload: { text: string; resolve_handoff?: boolean }
): Promise<ChatbotSessionRecord> {
  const res = await apiClient.post<ChatbotSessionRecord>(
    `/api/v1/chatbot/sessions/${sessionId}/reply/`,
    payload
  );
  return res.data;
}

export async function dispatchWhatsAppMessageApi(payload: {
  recipient_phone: string;
  language: ChatbotLanguageValue;
  template_code?: string;
  body?: string;
}): Promise<MessageDispatchLogRecord> {
  const res = await apiClient.post<MessageDispatchLogRecord>(
    "/api/v1/messaging/whatsapp/send/",
    payload
  );
  return res.data;
}

export async function fetchDispatchLogsApi(): Promise<MessageDispatchLogRecord[]> {
  const res = await apiClient.get<MessageDispatchLogRecord[]>("/api/v1/messaging/dispatch-logs/");
  return res.data;
}

// ---------------- Phase 5: M4 Aptitude Tests & Browser Proctoring ----------------

export type QuestionDifficultyValue = "easy" | "medium" | "hard";
export type AttemptStatusValue =
  | "invited"
  | "in_progress"
  | "submitted"
  | "frozen"
  | "terminated"
  | "expired";
export type IntegrityReviewStatusValue =
  | "not_required"
  | "pending_review"
  | "cleared_valid"
  | "malpractice_rejected";
export type ViolationTypeValue =
  | "no_face"
  | "multiple_faces"
  | "looking_away"
  | "talking_noise"
  | "tab_switch"
  | "fullscreen_exit"
  | "screen_share_stopped"
  | "copy_paste"
  | "phone_detected";

export interface QuestionRecord {
  id: string;
  topic: string;
  difficulty: QuestionDifficultyValue;
  question_text: string;
  options_json: string[];
  correct_option_index: number;
  marks: number;
  explanation: string;
  is_active: boolean;
  created_by_email: string;
  created_at: string;
}

export interface AptitudeTestRecord {
  id: string;
  job_id: string;
  job_title: string;
  title: string;
  instructions: string;
  duration_minutes: number;
  pass_mark_percent: number;
  easy_count: number;
  medium_count: number;
  hard_count: number;
  randomize_questions: boolean;
  invite_validity_hours: number;
  is_active: boolean;
  attempts_count: number;
  created_at: string;
}

export interface ProctoringViolationRecord {
  id: string;
  violation_type: ViolationTypeValue;
  strike_number: number;
  points_deducted: number;
  evidence_type: "screenshot" | "clip_10s";
  has_evidence: boolean;
  evidence_content_type: string;
  evidence_size_bytes: number;
  is_eye_gaze_only: boolean;
  details: string;
  occurred_at: string;
}

export interface TestAnswerSummaryRecord {
  id: string;
  question_id: string;
  question_text: string;
  topic: string;
  selected_option_index: number | null;
  is_correct: boolean;
  time_spent_seconds: number;
}

export interface TestAttemptStaffRecord {
  id: string;
  test_id: string;
  test_title: string;
  job_id: string;
  job_title: string;
  duration_minutes: number;
  application_id: string;
  application_status: string;
  candidate_id: string;
  candidate_name: string;
  candidate_email: string;
  invite_token: string;
  invite_expires_at: string;
  status: AttemptStatusValue;
  camera_ready: boolean;
  microphone_ready: boolean;
  screen_share_ready: boolean;
  id_photo_checked: boolean;
  rules_accepted: boolean;
  recording_consent_accepted: boolean;
  started_at: string | null;
  deadline_at: string | null;
  submitted_at: string | null;
  total_questions: number;
  correct_count: number;
  wrong_count: number;
  skipped_count: number;
  score_percentage: number;
  total_time_seconds: number;
  violation_count: number;
  integrity_score: number;
  is_flagged: boolean;
  strike_action_applied: string;
  integrity_review_status: IntegrityReviewStatusValue;
  reviewed_by_email: string;
  review_decision_reason: string;
  reviewed_at: string | null;
  passed: boolean;
  violations: ProctoringViolationRecord[];
  answers: TestAnswerSummaryRecord[];
  created_at: string;
}

export interface CandidatePaperQuestionRecord {
  question_id: string;
  order: number;
  topic: string;
  difficulty: QuestionDifficultyValue;
  question_text: string;
  options: string[];
  marks: number;
}

export interface CandidateAttemptRecord {
  id: string;
  test_id: string;
  test_title: string;
  instructions: string;
  job_title: string;
  duration_minutes: number;
  invite_expires_at: string;
  status: AttemptStatusValue;
  camera_ready: boolean;
  microphone_ready: boolean;
  screen_share_ready: boolean;
  id_photo_checked: boolean;
  rules_accepted: boolean;
  recording_consent_accepted: boolean;
  started_at: string | null;
  deadline_at: string | null;
  submitted_at: string | null;
  total_questions: number;
  correct_count: number;
  wrong_count: number;
  skipped_count: number;
  score_percentage: number;
  violation_count: number;
  integrity_score: number;
  is_flagged: boolean;
  strike_action_applied: string;
  integrity_review_status: IntegrityReviewStatusValue;
  passed: boolean;
  strike_policy: "freeze" | "terminate";
  question_paper: CandidatePaperQuestionRecord[];
  saved_answers: Record<string, number | null>;
  violations: ProctoringViolationRecord[];
}

export async function fetchQuestionsApi(params?: {
  difficulty?: string;
  topic?: string;
}): Promise<QuestionRecord[]> {
  const res = await apiClient.get<QuestionRecord[]>("/api/v1/aptitude/questions/", { params });
  return res.data;
}

export async function createQuestionApi(payload: {
  topic: string;
  difficulty: QuestionDifficultyValue;
  question_text: string;
  options_json: string[];
  correct_option_index: number;
  marks: number;
  explanation?: string;
}): Promise<QuestionRecord> {
  const res = await apiClient.post<QuestionRecord>("/api/v1/aptitude/questions/", payload);
  return res.data;
}

export async function importQuestionsApi(payload: {
  csv_text?: string;
  items?: Array<{
    topic: string;
    difficulty: QuestionDifficultyValue;
    question_text: string;
    options_json: string[];
    correct_option_index: number;
    marks: number;
    explanation?: string;
  }>;
}): Promise<QuestionRecord[]> {
  const res = await apiClient.post<QuestionRecord[]>("/api/v1/aptitude/questions/import/", payload);
  return res.data;
}

export async function deleteQuestionApi(questionId: string): Promise<void> {
  await apiClient.delete(`/api/v1/aptitude/questions/${questionId}/`);
}

export async function fetchAptitudeTestsApi(params?: {
  job_id?: string;
}): Promise<AptitudeTestRecord[]> {
  const res = await apiClient.get<AptitudeTestRecord[]>("/api/v1/aptitude/tests/", { params });
  return res.data;
}

export async function createAptitudeTestApi(payload: {
  job_id: string;
  title: string;
  instructions?: string;
  duration_minutes: number;
  pass_mark_percent: number;
  easy_count: number;
  medium_count: number;
  hard_count: number;
  randomize_questions: boolean;
  invite_validity_hours: number;
}): Promise<AptitudeTestRecord> {
  const res = await apiClient.post<AptitudeTestRecord>("/api/v1/aptitude/tests/", payload);
  return res.data;
}

export async function inviteCandidateAptitudeApi(
  testId: string,
  payload: { application_id: string; validity_hours?: number }
): Promise<TestAttemptStaffRecord> {
  const res = await apiClient.post<TestAttemptStaffRecord>(
    `/api/v1/aptitude/tests/${testId}/invite/`,
    payload
  );
  return res.data;
}

export async function fetchProctoringAttemptsApi(params?: {
  flagged_only?: boolean;
  status?: string;
}): Promise<TestAttemptStaffRecord[]> {
  const res = await apiClient.get<TestAttemptStaffRecord[]>("/api/v1/proctoring/attempts/", {
    params,
  });
  return res.data;
}

export async function fetchProctoringAttemptDetailApi(
  attemptId: string
): Promise<TestAttemptStaffRecord> {
  const res = await apiClient.get<TestAttemptStaffRecord>(
    `/api/v1/proctoring/attempts/${attemptId}/`
  );
  return res.data;
}

export async function reviewProctoringAttemptApi(
  attemptId: string,
  payload: { decision: "valid" | "malpractice"; reason: string }
): Promise<TestAttemptStaffRecord> {
  const res = await apiClient.post<TestAttemptStaffRecord>(
    `/api/v1/proctoring/attempts/${attemptId}/review/`,
    payload
  );
  return res.data;
}

export async function downloadProctoringEvidenceBlobApi(violationId: string): Promise<Blob> {
  const res = await apiClient.get<Blob>(
    `/api/v1/proctoring/violations/${violationId}/evidence/`,
    { responseType: "blob" }
  );
  return res.data;
}

export async function fetchCandidateAptitudeAttemptsApi(): Promise<CandidateAttemptRecord[]> {
  const res = await apiClient.get<CandidateAttemptRecord[]>(
    "/api/v1/candidate/aptitude/attempts/"
  );
  return res.data;
}

export async function fetchCandidateAptitudeDetailApi(
  attemptId: string
): Promise<CandidateAttemptRecord> {
  const res = await apiClient.get<CandidateAttemptRecord>(
    `/api/v1/candidate/aptitude/attempts/${attemptId}/`
  );
  return res.data;
}

export async function startCandidateAptitudeApi(
  attemptId: string,
  payload:
    | FormData
    | {
        camera_ready: boolean;
        microphone_ready: boolean;
        screen_share_ready: boolean;
        id_photo_checked: boolean;
        rules_accepted: boolean;
        recording_consent_accepted: boolean;
      }
): Promise<CandidateAttemptRecord> {
  const res = await apiClient.post<CandidateAttemptRecord>(
    `/api/v1/candidate/aptitude/attempts/${attemptId}/start/`,
    payload
  );
  return res.data;
}

export async function saveCandidateAptitudeAnswerApi(
  attemptId: string,
  payload: { question_id: string; selected_option_index: number | null; time_spent_seconds: number }
): Promise<{ question_id: string; selected_option_index: number | null; time_spent_seconds: number }> {
  const res = await apiClient.post(
    `/api/v1/candidate/aptitude/attempts/${attemptId}/answers/`,
    payload
  );
  return res.data;
}

export async function reportCandidateViolationApi(
  attemptId: string,
  payload:
    | FormData
    | {
        violation_type: ViolationTypeValue;
        evidence_type?: "screenshot" | "clip_10s";
        details?: string;
      }
): Promise<{ warning_banner: string; attempt: CandidateAttemptRecord }> {
  const res = await apiClient.post(
    `/api/v1/candidate/aptitude/attempts/${attemptId}/violations/`,
    payload
  );
  return res.data;
}

export async function submitCandidateAptitudeApi(
  attemptId: string
): Promise<CandidateAttemptRecord> {
  const res = await apiClient.post<CandidateAttemptRecord>(
    `/api/v1/candidate/aptitude/attempts/${attemptId}/submit/`
  );
  return res.data;
}

// --- Phase 6: M5 Scheduling, Availability, AI Round 1 Room & Weighted Scorecards ---

export type CalendarProviderValue = "internal" | "microsoft_outlook" | "google_calendar";
export type InterviewStatusValue =
  | "pending_slot"
  | "scheduled"
  | "rescheduled"
  | "in_progress"
  | "completed"
  | "no_show_retry"
  | "no_show"
  | "cancelled";

export interface InterviewerAvailabilityRecord {
  id: string;
  company_id: string;
  interviewer_id: string;
  interviewer_name: string;
  job_id: string | null;
  job_title: string;
  start_at: string;
  end_at: string;
  timezone: string;
  calendar_provider: CalendarProviderValue;
  is_booked: boolean;
  created_at: string;
}

export interface InterviewScorecardRecord {
  id: string;
  technical_score: number;
  problem_solving_score: number;
  practical_score: number;
  communication_score: number;
  confidence_score: number;
  weighted_total_score: number;
  passed: boolean;
  strengths_json: string[];
  weak_areas_json: string[];
  evidence_json: Array<{
    question_index: number;
    dimension: string;
    question_excerpt: string;
    answer_excerpt: string;
    matched_concepts: string[];
    turn_score: number;
  }>;
  summary_reason: string;
  model_version: string;
  ai_evaluation_id: string | null;
  human_reviewer_name: string;
  human_notes: string;
  human_reviewed_at: string | null;
  created_at: string;
}

export interface InterviewTranscriptTurn {
  question_index: number;
  dimension: string;
  question_text: string;
  answer_text: string;
  duration_seconds: number;
  used_voice: boolean;
  is_followup: boolean;
  timestamp: string;
}

export interface InterviewTranscriptRecord {
  id: string;
  turns_json: InterviewTranscriptTurn[];
  full_transcript_text: string;
  speech_adapter_mode: string;
  language: string;
  updated_at: string;
}

export interface InterviewRecordingMetaRecord {
  id: string;
  content_type: string;
  size_bytes: number;
  duration_seconds: number;
  storage_mode: string;
  consent_verified: boolean;
  created_at: string;
}

export interface InterviewStaffRecord {
  id: string;
  company_id: string;
  application_id: string;
  job_id: string;
  job_title: string;
  candidate_id: string;
  candidate_name: string;
  candidate_email: string;
  interviewer_id: string | null;
  interviewer_name: string;
  scheduled_by_name: string;
  slot_id: string | null;
  round_number: number;
  round_type: string;
  title: string;
  mode: "ai_voice_video" | "live_video";
  status: InterviewStatusValue;
  question_count: number;
  duration_minutes: number;
  scheduled_start_at: string | null;
  scheduled_end_at: string | null;
  calendar_provider: CalendarProviderValue;
  calendar_sync_mode: string;
  external_calendar_event_id: string;
  meeting_link: string;
  reschedule_count: number;
  no_show_count: number;
  recording_consent_accepted: boolean;
  recording_consent_at: string | null;
  recording_withdrawn_at: string | null;
  started_at: string | null;
  completed_at: string | null;
  passed: boolean;
  scorecard: InterviewScorecardRecord | null;
  transcript: InterviewTranscriptRecord | null;
  recordings: InterviewRecordingMetaRecord[];
  can_view_recordings: boolean;
  created_at: string;
}

export interface InterviewCandidateQuestion {
  index: number;
  dimension: string;
  question_text: string;
  is_followup: boolean;
}

export interface InterviewCandidateRecord {
  id: string;
  application_id: string;
  job_id: string;
  job_title: string;
  interviewer_name: string;
  round_number: number;
  round_type: string;
  title: string;
  mode: "ai_voice_video" | "live_video";
  status: InterviewStatusValue;
  question_count: number;
  duration_minutes: number;
  scheduled_start_at: string | null;
  scheduled_end_at: string | null;
  calendar_provider: CalendarProviderValue;
  meeting_link: string;
  reschedule_count: number;
  no_show_count: number;
  can_book: boolean;
  can_reschedule: boolean;
  recording_consent_accepted: boolean;
  recording_consent_at: string | null;
  recording_withdrawn_at: string | null;
  current_question_index: number;
  started_at: string | null;
  completed_at: string | null;
  passed: boolean;
  questions: InterviewCandidateQuestion[];
  transcript: InterviewTranscriptRecord | null;
  scorecard: InterviewScorecardRecord | null;
  created_at: string;
}

export async function fetchInterviewerAvailabilityApi(params?: {
  available_only?: boolean;
  job_id?: string;
}): Promise<InterviewerAvailabilityRecord[]> {
  const res = await apiClient.get<InterviewerAvailabilityRecord[]>(
    "/api/v1/interviews/availability/",
    { params }
  );
  return res.data;
}

export async function createInterviewerAvailabilityApi(payload: {
  start_at: string;
  end_at: string;
  calendar_provider: CalendarProviderValue;
  job_id?: string | null;
  interviewer_id?: string | null;
}): Promise<InterviewerAvailabilityRecord> {
  const res = await apiClient.post<InterviewerAvailabilityRecord>(
    "/api/v1/interviews/availability/",
    payload
  );
  return res.data;
}

export async function fetchInterviewsApi(params?: {
  status?: string;
}): Promise<InterviewStaffRecord[]> {
  const res = await apiClient.get<InterviewStaffRecord[]>("/api/v1/interviews/", { params });
  return res.data;
}

export async function scheduleInterviewApi(payload: {
  application_id: string;
  title?: string;
  mode?: "ai_voice_video" | "live_video";
  question_count?: number;
  duration_minutes?: number;
  calendar_provider?: CalendarProviderValue;
  interviewer_id?: string | null;
  slot_id?: string | null;
  scheduled_start_at?: string | null;
}): Promise<InterviewStaffRecord> {
  const res = await apiClient.post<InterviewStaffRecord>("/api/v1/interviews/", payload);
  return res.data;
}

export async function fetchInterviewDetailApi(interviewId: string): Promise<InterviewStaffRecord> {
  const res = await apiClient.get<InterviewStaffRecord>(`/api/v1/interviews/${interviewId}/`);
  return res.data;
}

export async function updateInterviewStaffApi(
  interviewId: string,
  payload: { human_notes?: string; interviewer_id?: string | null }
): Promise<InterviewStaffRecord> {
  const res = await apiClient.patch<InterviewStaffRecord>(
    `/api/v1/interviews/${interviewId}/`,
    payload
  );
  return res.data;
}

export async function markInterviewNoShowApi(
  interviewId: string,
  reason = ""
): Promise<InterviewStaffRecord> {
  const res = await apiClient.post<InterviewStaffRecord>(
    `/api/v1/interviews/${interviewId}/no-show/`,
    { reason }
  );
  return res.data;
}

export async function downloadInterviewRecordingBlobApi(
  interviewId: string,
  recordingId?: string
): Promise<Blob> {
  const metaRes = await apiClient.get<{ download_url: string }>(
    `/api/v1/interviews/${interviewId}/recording/`,
    { params: recordingId ? { recording_id: recordingId } : undefined }
  );
  const blobRes = await apiClient.get<Blob>(metaRes.data.download_url, { responseType: "blob" });
  return blobRes.data;
}

export async function fetchCandidateInterviewsApi(): Promise<{
  interviews: InterviewCandidateRecord[];
  available_slots: InterviewerAvailabilityRecord[];
}> {
  const res = await apiClient.get<{
    interviews: InterviewCandidateRecord[];
    available_slots: InterviewerAvailabilityRecord[];
  }>("/api/v1/candidate/interviews/");
  return res.data;
}

export async function fetchCandidateInterviewDetailApi(
  interviewId: string
): Promise<InterviewCandidateRecord> {
  const res = await apiClient.get<InterviewCandidateRecord>(
    `/api/v1/candidate/interviews/${interviewId}/`
  );
  return res.data;
}

export async function bookCandidateSlotApi(
  interviewId: string,
  slotId: string
): Promise<InterviewCandidateRecord> {
  const res = await apiClient.post<InterviewCandidateRecord>(
    `/api/v1/candidate/interviews/${interviewId}/book-slot/`,
    { slot_id: slotId }
  );
  return res.data;
}

export async function rescheduleCandidateInterviewApi(
  interviewId: string,
  slotId: string,
  reason = ""
): Promise<InterviewCandidateRecord> {
  const res = await apiClient.post<InterviewCandidateRecord>(
    `/api/v1/candidate/interviews/${interviewId}/reschedule/`,
    { slot_id: slotId, reason }
  );
  return res.data;
}

export async function submitCandidateInterviewConsentApi(
  interviewId: string,
  accepted: boolean
): Promise<InterviewCandidateRecord> {
  const res = await apiClient.post<InterviewCandidateRecord>(
    `/api/v1/candidate/interviews/${interviewId}/consent/`,
    { accepted }
  );
  return res.data;
}

export async function startCandidateInterviewApi(interviewId: string): Promise<{
  interview: InterviewCandidateRecord;
  current_question: InterviewCandidateQuestion | null;
  speech: { speech_adapter_mode: string; voice_name?: string; ssml_preview?: string };
}> {
  const res = await apiClient.post(`/api/v1/candidate/interviews/${interviewId}/start/`);
  return res.data;
}

export async function submitCandidateInterviewTurnApi(
  interviewId: string,
  payload: {
    question_index: number;
    answer_text: string;
    duration_seconds?: number;
    used_voice?: boolean;
  }
): Promise<{
  turn: InterviewTranscriptTurn;
  followup_generated: InterviewCandidateQuestion | null;
  next_question: InterviewCandidateQuestion | null;
  speech: { speech_adapter_mode: string; voice_name?: string; ssml_preview?: string } | null;
  ready_to_complete: boolean;
  total_questions: number;
  answered_count: number;
}> {
  const res = await apiClient.post(
    `/api/v1/candidate/interviews/${interviewId}/turns/`,
    payload
  );
  return res.data;
}

export async function uploadCandidateInterviewRecordingApi(
  interviewId: string,
  formData: FormData
): Promise<{ recording_id: string; content_type: string; size_bytes: number; storage_mode: string }> {
  const res = await apiClient.post(
    `/api/v1/candidate/interviews/${interviewId}/recording/`,
    formData
  );
  return res.data;
}

export async function completeCandidateInterviewApi(interviewId: string): Promise<{
  interview: InterviewCandidateRecord;
  scorecard: InterviewScorecardRecord;
}> {
  const res = await apiClient.post(`/api/v1/candidate/interviews/${interviewId}/complete/`);
  return res.data;
}

// ============================================================================
// Phase 7 — M6 Round 2 Coding, Debugging, Real-Time & Practical Assessments
// ============================================================================

export type RoleTrackValue =
  | "frontend"
  | "backend"
  | "full_stack"
  | "python"
  | "java"
  | "data_analytics"
  | "ai_ml"
  | "cloud"
  | "testing"
  | "other";

export type TaskTypeValue = "coding" | "debugging" | "realtime" | "project";

export type CodeLanguageValue = "python" | "javascript" | "java" | "sql";

export const ROLE_TRACK_OPTIONS: Array<{ value: RoleTrackValue; label: string }> = [
  { value: "frontend", label: "Frontend" },
  { value: "backend", label: "Backend" },
  { value: "full_stack", label: "Full Stack" },
  { value: "python", label: "Python" },
  { value: "java", label: "Java" },
  { value: "data_analytics", label: "Data Analytics" },
  { value: "ai_ml", label: "AI/ML" },
  { value: "cloud", label: "Cloud" },
  { value: "testing", label: "Testing" },
  { value: "other", label: "Others" },
];

export interface ProblemTestCaseRecord {
  id: string;
  label: string;
  input_data: string;
  expected_output: string;
  is_hidden?: boolean;
  weight?: number;
  order_index: number;
}

export interface CodingProblemStaffRecord {
  id: string;
  assessment_id: string | null;
  role_track: RoleTrackValue;
  role_track_label: string;
  task_type: TaskTypeValue;
  task_type_label: string;
  title: string;
  prompt: string;
  language: CodeLanguageValue;
  judge0_language_id: number;
  starter_code: string;
  reference_solution: string;
  expected_project_keywords: string[];
  max_marks: number;
  order_index: number;
  test_cases: ProblemTestCaseRecord[];
  created_at: string;
}

export interface CodingProblemCandidateRecord {
  id: string;
  role_track: RoleTrackValue;
  role_track_label: string;
  task_type: TaskTypeValue;
  task_type_label: string;
  title: string;
  prompt: string;
  language: CodeLanguageValue;
  judge0_language_id: number;
  starter_code: string;
  max_marks: number;
  order_index: number;
  sample_test_cases: ProblemTestCaseRecord[];
}

export interface RoleAssessmentRecord {
  id: string;
  title: string;
  role_track: RoleTrackValue;
  role_track_label: string;
  job_id: string | null;
  job_title: string;
  instructions: string;
  duration_minutes: number;
  pass_mark_percent: string;
  is_active: boolean;
  problem_count: number;
  problems: CodingProblemStaffRecord[];
  created_at: string;
}

export interface ExecutionResultRecord {
  id: string;
  test_case_id: string | null;
  case_label: string;
  is_hidden: boolean;
  judge0_token: string;
  status_id: number;
  status_description: string;
  stdout: string;
  stderr: string;
  compile_output: string;
  execution_time_ms: number;
  memory_kb: number;
  passed: boolean;
}

export interface PlagiarismFindingRecord {
  id: string;
  submission_id: string;
  matched_submission_id: string;
  matched_candidate_name: string;
  matched_candidate_email: string;
  similarity_percent: string;
  flagged: boolean;
  summary: string;
  created_at: string;
}

export interface CodeSubmissionRecord {
  id: string;
  problem_id: string;
  problem_title: string;
  task_type?: TaskTypeValue;
  language: CodeLanguageValue;
  source_code: string;
  project_summary: string;
  submission_type: "run_sample" | "final_submit";
  score_percent: string;
  passed_cases: number;
  total_cases: number;
  execution_mode: string;
  sandbox_isolated: boolean;
  execution_results: ExecutionResultRecord[];
  plagiarism_findings?: PlagiarismFindingRecord[];
  created_at: string;
}

export interface Round2EvidencePayload {
  role_track?: string;
  pass_mark_percent?: number;
  tasks?: Array<{
    problem_id: string;
    title: string;
    task_type: string;
    score_percent: number;
    max_marks: number;
    summary: string;
  }>;
  strengths?: string[];
  gaps?: string[];
  copy_paste_count?: number;
  tab_switch_count?: number;
  plagiarism_flagged?: boolean;
  max_plagiarism_percent?: number;
}

export interface AssessmentAttemptStaffRecord {
  id: string;
  application_id: string;
  candidate_id: string;
  candidate_name: string;
  candidate_email: string;
  job_id: string;
  job_title: string;
  assessment_id: string;
  assessment_title: string;
  role_track: RoleTrackValue;
  role_track_label: string;
  pass_mark_percent: string;
  assigned_reviewer_id: string | null;
  assigned_reviewer_name: string;
  status: "invited" | "in_progress" | "submitted" | "passed" | "failed";
  instructions_accepted: boolean;
  started_at: string | null;
  submitted_at: string | null;
  expires_at: string | null;
  total_score: string;
  passed: boolean;
  copy_paste_count: number;
  tab_switch_count: number;
  integrity_events_json: Array<{
    event_type: string;
    problem_id?: string;
    details?: string;
    timestamp: string;
  }>;
  plagiarism_flagged: boolean;
  max_plagiarism_percent: string;
  ai_evaluation_summary: string;
  ai_evidence_json: Round2EvidencePayload;
  ai_model_version: string;
  reviewer_notes: string;
  reviewed_by_id: string | null;
  reviewed_at: string | null;
  problems: CodingProblemStaffRecord[];
  submissions: CodeSubmissionRecord[];
  created_at: string;
}

export interface AssessmentAttemptCandidateRecord {
  id: string;
  application_id: string;
  job_title: string;
  assessment_id: string;
  assessment_title: string;
  role_track: RoleTrackValue;
  role_track_label: string;
  instructions: string;
  duration_minutes: number;
  pass_mark_percent: string;
  status: "invited" | "in_progress" | "submitted" | "passed" | "failed";
  instructions_accepted: boolean;
  started_at: string | null;
  submitted_at: string | null;
  expires_at: string | null;
  total_score: string;
  passed: boolean;
  copy_paste_count: number;
  tab_switch_count: number;
  ai_evaluation_summary: string;
  ai_evidence_json: Round2EvidencePayload;
  problems: CodingProblemCandidateRecord[];
  submissions: CodeSubmissionRecord[];
  created_at: string;
}

export async function fetchRound2ProblemsApi(params?: {
  role_track?: string;
  task_type?: string;
}): Promise<CodingProblemStaffRecord[]> {
  const res = await apiClient.get<CodingProblemStaffRecord[]>("/api/v1/assessments/problems/", {
    params,
  });
  return res.data;
}

export async function createRound2ProblemApi(payload: {
  assessment_id?: string | null;
  role_track: RoleTrackValue;
  task_type: TaskTypeValue;
  title: string;
  prompt: string;
  language: CodeLanguageValue;
  starter_code?: string;
  reference_solution?: string;
  expected_project_keywords?: string[];
  max_marks?: number;
  test_cases?: Array<{
    label?: string;
    input_data?: string;
    expected_output: string;
    is_hidden?: boolean;
    weight?: number;
  }>;
}): Promise<CodingProblemStaffRecord> {
  const res = await apiClient.post<CodingProblemStaffRecord>(
    "/api/v1/assessments/problems/",
    payload
  );
  return res.data;
}

export async function fetchRoleAssessmentsApi(
  role_track?: string
): Promise<RoleAssessmentRecord[]> {
  const res = await apiClient.get<RoleAssessmentRecord[]>("/api/v1/assessments/", {
    params: role_track ? { role_track } : undefined,
  });
  return res.data;
}

export async function createRoleAssessmentApi(payload: {
  title: string;
  role_track: RoleTrackValue;
  job_id?: string | null;
  instructions?: string;
  duration_minutes?: number;
  pass_mark_percent?: number;
  problem_ids?: string[];
}): Promise<RoleAssessmentRecord> {
  const res = await apiClient.post<RoleAssessmentRecord>("/api/v1/assessments/", payload);
  return res.data;
}

export async function fetchRound2AssignmentsApi(params?: {
  plagiarism_flagged?: boolean;
}): Promise<AssessmentAttemptStaffRecord[]> {
  const res = await apiClient.get<AssessmentAttemptStaffRecord[]>(
    "/api/v1/assessments/assignments/",
    { params: params?.plagiarism_flagged ? { plagiarism_flagged: "true" } : undefined }
  );
  return res.data;
}

export async function assignRound2AssessmentApi(payload: {
  application_id: string;
  assessment_id: string;
  assigned_reviewer_id?: string | null;
}): Promise<AssessmentAttemptStaffRecord> {
  const res = await apiClient.post<AssessmentAttemptStaffRecord>(
    "/api/v1/assessments/assignments/",
    payload
  );
  return res.data;
}

export async function fetchRound2AssignmentDetailApi(
  attemptId: string
): Promise<AssessmentAttemptStaffRecord> {
  const res = await apiClient.get<AssessmentAttemptStaffRecord>(
    `/api/v1/assessments/assignments/${attemptId}/`
  );
  return res.data;
}

export async function saveRound2ReviewerNotesApi(
  attemptId: string,
  payload: { reviewer_notes: string; clear_plagiarism_flag?: boolean }
): Promise<AssessmentAttemptStaffRecord> {
  const res = await apiClient.patch<AssessmentAttemptStaffRecord>(
    `/api/v1/assessments/assignments/${attemptId}/`,
    payload
  );
  return res.data;
}

export async function fetchCandidateAssessmentsApi(): Promise<AssessmentAttemptCandidateRecord[]> {
  const res = await apiClient.get<AssessmentAttemptCandidateRecord[]>(
    "/api/v1/candidate/assessments/"
  );
  return res.data;
}

export async function fetchCandidateAssessmentDetailApi(
  attemptId: string
): Promise<AssessmentAttemptCandidateRecord> {
  const res = await apiClient.get<AssessmentAttemptCandidateRecord>(
    `/api/v1/candidate/assessments/${attemptId}/`
  );
  return res.data;
}

export async function startCandidateAssessmentApi(
  attemptId: string,
  instructions_accepted = true
): Promise<AssessmentAttemptCandidateRecord> {
  const res = await apiClient.post<AssessmentAttemptCandidateRecord>(
    `/api/v1/candidate/assessments/${attemptId}/start/`,
    { instructions_accepted }
  );
  return res.data;
}

export async function runCandidateSampleTestsApi(
  attemptId: string,
  payload: { problem_id: string; language?: CodeLanguageValue; source_code: string }
): Promise<CodeSubmissionRecord> {
  const res = await apiClient.post<CodeSubmissionRecord>(
    `/api/v1/candidate/assessments/${attemptId}/run/`,
    payload
  );
  return res.data;
}

export async function recordCandidateIntegrityEventApi(
  attemptId: string,
  payload: {
    event_type: "copy_paste" | "tab_switch" | "window_blur";
    problem_id?: string;
    details?: string;
  }
): Promise<AssessmentAttemptCandidateRecord> {
  const res = await apiClient.post<AssessmentAttemptCandidateRecord>(
    `/api/v1/candidate/assessments/${attemptId}/integrity-event/`,
    payload
  );
  return res.data;
}

export async function submitCandidateAssessmentApi(
  attemptId: string,
  solutions: Array<{
    problem_id: string;
    language?: CodeLanguageValue;
    source_code?: string;
    project_summary?: string;
  }>
): Promise<AssessmentAttemptCandidateRecord> {
  const res = await apiClient.post<AssessmentAttemptCandidateRecord>(
    `/api/v1/candidate/assessments/${attemptId}/submit/`,
    { solutions }
  );
  return res.data;
}

// =========================================================================
// Phase 8 — M7 Client Portal, Sharing, Hire Confidence & HR Decision APIs
// =========================================================================

export interface ClientOrganizationRecord {
  id: string;
  name: string;
  contact_email: string;
  industry: string;
  allow_recording_access: boolean;
  is_active: boolean;
  created_at: string;
}

export interface ClientJobRequestRecord {
  id: string;
  client_id: string | null;
  client_name: string;
  requested_by_name: string;
  title: string;
  department: string;
  description: string;
  skills_json: string[];
  min_experience_years: number;
  max_experience_years: number;
  salary_min_inr: number;
  salary_max_inr: number;
  location: string;
  openings_count: number;
  status: "submitted" | "converted" | "declined";
  converted_job_id: string | null;
  converted_job_title: string;
  converted_job_status: string;
  converted_at: string | null;
  created_at: string;
}

export interface ClientFeedbackEntry {
  id: string;
  author_name: string;
  action: "comment" | "shortlisted" | "approved" | "rejected";
  comment: string;
  created_at: string;
}

export interface SharedCandidateRecordItem {
  id: string;
  client_id: string | null;
  client_name: string;
  application_id: string;
  application_status: string;
  candidate_id: string;
  candidate_name: string;
  candidate_role: string;
  job_id: string;
  job_title: string;
  shared_by_name: string;
  share_note: string;
  allow_recording_access: boolean;
  status: "shared" | "shortlisted" | "approved" | "rejected";
  decision_comment: string;
  decided_at: string | null;
  stage_summary: {
    screening_score: number | null;
    aptitude_score: number | null;
    integrity_score: number | null;
    round1_score: number | null;
    round2_score: number | null;
  };
  feedback_entries: ClientFeedbackEntry[];
  created_at: string;
}

export interface HireConfidenceReportRecord {
  id: string;
  application_id: string;
  candidate_id: string;
  generated_by_name: string;
  confidence_score: number;
  recommendation: string;
  summary: string;
  stage_scores_json: Record<string, unknown>;
  evidence_json: {
    candidate_experience_years?: number;
    candidate_skills?: string[];
    stage_scores?: Record<string, unknown>;
    strengths?: string[];
    risks_and_gaps?: string[];
    evidence_items?: Array<{ stage: string; score: number | null; details: string }>;
    client_comments?: string[];
    protected_attributes_stripped?: boolean;
  };
  model_version: string;
  created_at: string;
}

export interface HRInterviewRecord {
  id: string;
  application_id: string;
  application_status: string;
  candidate_id: string;
  candidate_name: string;
  job_id: string;
  job_title: string;
  hr_reviewer_id: string | null;
  hr_reviewer_name: string;
  scheduled_by_name: string;
  scheduled_start_at: string;
  duration_minutes: number;
  meeting_provider: "microsoft_teams" | "google_meet";
  meeting_link: string;
  calendar_event_id: string;
  calendar_sync_mode: string;
  status: "scheduled" | "completed" | "cancelled";
  final_decision: "pending" | "selected" | "rejected" | "on_hold";
  decision_reason: string;
  decided_by_name: string;
  decided_at: string | null;
  created_at: string;
}

export interface HRFeedbackRecord {
  id: string;
  application_id: string;
  hr_interview_id: string | null;
  author_name: string;
  decision: "selected" | "rejected" | "on_hold";
  communication_rating: number;
  culture_fit_rating: number;
  compensation_alignment: string;
  feedback_notes: string;
  decision_reason: string;
  created_at: string;
}

export interface HRApplicationQueueItem {
  application_id: string;
  candidate_id: string;
  candidate_name: string;
  candidate_role: string;
  job_id: string;
  job_title: string;
  is_agency_job: boolean;
  status: string;
  screening_score: number | null;
  round1_score: number | null;
  round2_score: number | null;
  client_share_status: string | null;
  confidence_score: number | null;
  recommendation: string | null;
  latest_hr_decision: string | null;
  updated_at: string;
}

export interface ApplicationFullHistoryResponse {
  application: {
    id: string;
    status: string;
    applied_at: string;
    job_id: string;
    job_title: string;
    job_department: string;
    is_agency_job: boolean;
  };
  candidate: {
    id: string;
    full_name: string;
    current_role: string;
    total_experience_years: number;
    highest_education: string;
    current_location: string;
    notice_period_days: number | null;
    expected_salary_inr: number | null;
    skills: string[];
  };
  screening: {
    id: string;
    match_score: number;
    final_outcome: string;
    recommended_outcome: string;
    matched_skills: string[];
    missing_skills: string[];
    experience_gap_years: number;
    evidence_lines: Array<{ skill?: string; line?: string }>;
    reason_summary: string;
    fake_cv_flagged: boolean;
    override_reason: string;
  } | null;
  aptitude: {
    id: string;
    test_title: string;
    status: string;
    score_percentage: number;
    integrity_score: number;
    integrity_review_status: string;
    violation_count: number;
    passed: boolean;
    review_decision_reason: string;
  } | null;
  round1: {
    id: string;
    title: string;
    status: string;
    passed: boolean;
    scorecard: {
      technical_score: number;
      problem_solving_score: number;
      practical_score: number;
      communication_score: number;
      confidence_score: number;
      weighted_total_score: number;
      passed: boolean;
      strengths: string[];
      weak_areas: string[];
      summary_reason: string;
    } | null;
    recording_available: boolean;
    transcript_excerpt?: string;
    recordings?: Array<{
      id: string;
      content_type: string;
      duration_seconds: number;
      storage_mode: string;
      consent_verified: boolean;
    }>;
  } | null;
  round2: {
    id: string;
    assessment_title: string;
    role_track: string;
    status: string;
    total_score: number;
    passed: boolean;
    copy_paste_count: number;
    tab_switch_count: number;
    plagiarism_flagged: boolean;
    max_plagiarism_percent: number;
    ai_evaluation_summary: string;
    reviewer_notes: string;
  } | null;
  client_reviews: Array<{
    share_id: string;
    client_name: string;
    status: string;
    allow_recording_access: boolean;
    share_note: string;
    decision_comment: string;
    decided_at: string | null;
    feedback_entries: ClientFeedbackEntry[];
  }>;
  latest_hire_confidence_report: {
    id: string;
    confidence_score: number;
    recommendation: string;
    summary: string;
    stage_scores: Record<string, unknown>;
    evidence: HireConfidenceReportRecord["evidence_json"];
    model_version: string;
    created_at: string;
  } | null;
  hr_interviews: HRInterviewRecord[];
  hr_feedback: Array<{
    id: string;
    author_name: string;
    decision: string;
    communication_rating: number;
    culture_fit_rating: number;
    compensation_alignment: string;
    feedback_notes: string;
    decision_reason: string;
    created_at: string;
  }>;
  status_history: Array<{
    id: string;
    from_status: string;
    to_status: string;
    reason: string;
    changed_by_name: string;
    created_at: string;
  }>;
}

export async function fetchClientPortalJobRequestsApi(): Promise<ClientJobRequestRecord[]> {
  const res = await apiClient.get<ClientJobRequestRecord[]>("/api/v1/client/job-requests/");
  return res.data;
}

export async function createClientPortalJobRequestApi(payload: {
  title: string;
  department?: string;
  description: string;
  skills_json?: string[];
  min_experience_years?: number;
  max_experience_years?: number;
  salary_min_inr?: number;
  salary_max_inr?: number;
  location?: string;
  openings_count?: number;
}): Promise<ClientJobRequestRecord> {
  const res = await apiClient.post<ClientJobRequestRecord>("/api/v1/client/job-requests/", payload);
  return res.data;
}

export async function fetchClientSharedCandidatesApi(): Promise<SharedCandidateRecordItem[]> {
  const res = await apiClient.get<SharedCandidateRecordItem[]>(
    "/api/v1/client/shared-candidates/"
  );
  return res.data;
}

export async function fetchClientSharedCandidateDetailApi(shareId: string): Promise<{
  share: SharedCandidateRecordItem;
  history: ApplicationFullHistoryResponse;
}> {
  const res = await apiClient.get<{
    share: SharedCandidateRecordItem;
    history: ApplicationFullHistoryResponse;
  }>(`/api/v1/client/shared-candidates/${shareId}/`);
  return res.data;
}

export async function fetchClientSharedRecordingApi(shareId: string): Promise<{
  share_id: string;
  recordings: Array<{
    recording_id: string;
    interview_title: string;
    content_type: string;
    duration_seconds: number;
    storage_mode: string;
    consent_verified: boolean;
    transcript_excerpt: string;
  }>;
}> {
  const res = await apiClient.get(`/api/v1/client/shared-candidates/${shareId}/recording/`);
  return res.data;
}

export async function submitClientSharedCandidateDecisionApi(
  shareId: string,
  payload: {
    action: "comment" | "shortlisted" | "approved" | "rejected";
    comment?: string;
  }
): Promise<{
  share: SharedCandidateRecordItem;
  feedback: ClientFeedbackEntry;
}> {
  const res = await apiClient.post(`/api/v1/client/shared-candidates/${shareId}/decision/`, payload);
  return res.data;
}

export async function fetchHiringClientsApi(): Promise<ClientOrganizationRecord[]> {
  const res = await apiClient.get<ClientOrganizationRecord[]>("/api/v1/hiring/clients/");
  return res.data;
}

export async function provisionClientUserApi(
  clientId: string,
  payload: { email: string; full_name: string; title?: string }
): Promise<{
  user_id: string;
  client_id: string;
  email: string;
  full_name: string;
  setup_handoff: SetupHandoffRecord;
}> {
  const res = await apiClient.post(`/api/v1/hiring/clients/${clientId}/users/`, payload);
  return res.data;
}

export async function fetchStaffClientJobRequestsApi(): Promise<ClientJobRequestRecord[]> {
  const res = await apiClient.get<ClientJobRequestRecord[]>("/api/v1/hiring/job-requests/");
  return res.data;
}

export async function convertClientJobRequestApi(
  requestId: string,
  payload: { blind_screening_enabled?: boolean } = {}
): Promise<{ job_request: ClientJobRequestRecord; job: JobRecord }> {
  const res = await apiClient.post(
    `/api/v1/hiring/job-requests/${requestId}/convert/`,
    payload
  );
  return res.data;
}

export async function fetchStaffSharedCandidatesApi(): Promise<SharedCandidateRecordItem[]> {
  const res = await apiClient.get<SharedCandidateRecordItem[]>(
    "/api/v1/hiring/shared-candidates/"
  );
  return res.data;
}

export async function shareCandidateWithClientApi(payload: {
  application_id: string;
  client_id?: string | null;
  share_note?: string;
  allow_recording_access?: boolean;
}): Promise<SharedCandidateRecordItem> {
  const res = await apiClient.post<SharedCandidateRecordItem>(
    "/api/v1/hiring/shared-candidates/",
    payload
  );
  return res.data;
}

export async function updateSharedCandidateAccessApi(
  shareId: string,
  payload: { allow_recording_access?: boolean; share_note?: string }
): Promise<SharedCandidateRecordItem> {
  const res = await apiClient.patch<SharedCandidateRecordItem>(
    `/api/v1/hiring/shared-candidates/${shareId}/`,
    payload
  );
  return res.data;
}

export async function fetchHrApplicationsQueueApi(): Promise<HRApplicationQueueItem[]> {
  const res = await apiClient.get<HRApplicationQueueItem[]>("/api/v1/hiring/applications/");
  return res.data;
}

export async function fetchApplicationFullHistoryApi(
  applicationId: string
): Promise<ApplicationFullHistoryResponse> {
  const res = await apiClient.get<ApplicationFullHistoryResponse>(
    `/api/v1/hiring/applications/${applicationId}/history/`
  );
  return res.data;
}

export async function generateHireConfidenceReportApi(
  applicationId: string
): Promise<HireConfidenceReportRecord> {
  const res = await apiClient.post<HireConfidenceReportRecord>(
    `/api/v1/hiring/applications/${applicationId}/hire-confidence/`,
    {}
  );
  return res.data;
}

export async function fetchHrInterviewsApi(): Promise<HRInterviewRecord[]> {
  const res = await apiClient.get<HRInterviewRecord[]>("/api/v1/hiring/hr-interviews/");
  return res.data;
}

export async function scheduleHrInterviewApi(payload: {
  application_id: string;
  scheduled_start_at: string;
  duration_minutes?: number;
  meeting_provider?: "microsoft_teams" | "google_meet";
  hr_reviewer_id?: string | null;
}): Promise<HRInterviewRecord> {
  const res = await apiClient.post<HRInterviewRecord>("/api/v1/hiring/hr-interviews/", payload);
  return res.data;
}

export async function submitHrFinalDecisionApi(
  applicationId: string,
  payload: {
    decision: "selected" | "rejected" | "on_hold";
    feedback_notes: string;
    decision_reason: string;
    communication_rating?: number;
    culture_fit_rating?: number;
    compensation_alignment?: string;
    hr_interview_id?: string | null;
  }
): Promise<{
  application_status: string;
  feedback: HRFeedbackRecord;
  hr_interview: HRInterviewRecord | null;
}> {
  const res = await apiClient.post(`/api/v1/hiring/applications/${applicationId}/decision/`, payload);
  return res.data;
}

// ---------------- Phase 9: M7 Offers, Passkey Acceptance & 7-Doc Onboarding ----------------

export type OfferStatusValue =
  | "draft"
  | "pending_approval"
  | "approved"
  | "sent"
  | "accepted"
  | "declined"
  | "expired";

export type OnboardingDocStatusValue = "pending_upload" | "uploaded" | "verified" | "rejected";
export type JoiningStatusValue = "pending" | "reminder_sent" | "joined" | "not_joined";

export interface OfferTemplateRecord {
  id: string;
  name: string;
  designation: string;
  html_body: string;
  terms_and_conditions: string;
  default_probation_months: number;
  is_default: boolean;
  is_active: boolean;
  created_by_name: string;
  created_at: string;
}

export interface OfferLetterStaffRecord {
  id: string;
  application_id: string;
  application_status: string;
  candidate_id: string;
  candidate_name: string;
  candidate_email: string;
  job_id: string;
  job_title: string;
  template_id: string | null;
  status: OfferStatusValue;
  designation: string;
  work_location: string;
  joining_date: string;
  probation_months: number;
  validity_days: number;
  expires_at: string | null;
  annual_ctc_inr: number;
  ctc_breakup: Record<string, number>;
  terms_and_conditions: string;
  rendered_html: string;
  pdf_render_mode: string;
  has_pdf: boolean;
  created_by_name: string;
  approved_by_name: string;
  approved_at: string | null;
  sent_at: string | null;
  day5_reminder_sent_at: string | null;
  responded_at: string | null;
  accepted_at: string | null;
  accepted_ip: string | null;
  accepted_device?: string;
  accepted_passkey_id?: string | null;
  decline_reason: string;
  created_at: string;
}

export interface OfferLetterCandidateRecord {
  id: string;
  company_name: string;
  application_id: string;
  job_title: string;
  status: OfferStatusValue;
  designation: string;
  work_location: string;
  joining_date: string;
  probation_months: number;
  validity_days: number;
  expires_at: string | null;
  annual_ctc_inr: number;
  ctc_breakup: Record<string, number>;
  terms_and_conditions: string;
  rendered_html: string;
  has_pdf: boolean;
  sent_at: string | null;
  responded_at: string | null;
  accepted_at: string | null;
  accepted_device?: string;
  decline_reason: string;
  created_at: string;
}

export interface OfferClientSummaryRecord {
  id: string;
  application_id: string;
  candidate_name: string;
  job_title: string;
  designation: string;
  joining_date: string;
  status: OfferStatusValue;
  joining_status: JoiningStatusValue | null;
  sent_at: string | null;
  responded_at: string | null;
  created_at: string;
}

export interface NextBestCandidateRecord {
  application_id: string;
  candidate_id: string;
  candidate_name: string;
  status: string;
  score: number;
  reason: string;
}

export interface OnboardingDocumentRecord {
  id: string;
  offer_id: string;
  application_id: string;
  doc_type: string;
  doc_type_label: string;
  original_filename: string;
  content_type: string;
  size_bytes: number;
  storage_mode: string;
  masked_reference: string;
  status: OnboardingDocStatusValue;
  verification_reason: string;
  verified_by_name: string;
  verified_at: string | null;
  uploaded_at: string | null;
  reupload_count: number;
  has_file: boolean;
}

export interface OnboardingRecordItem {
  id: string;
  application_id: string;
  application_status: string;
  candidate_id: string;
  candidate_name: string;
  candidate_email: string;
  job_id: string;
  job_title: string;
  offer_id: string;
  designation: string;
  expected_joining_date: string;
  joining_status: JoiningStatusValue;
  reminder_count: number;
  last_reminder_at: string | null;
  joined_at: string | null;
  notes: string;
  confirmed_by_name: string;
  next_best_candidate_id: string | null;
  documents: OnboardingDocumentRecord[];
  created_at: string;
}

export async function fetchOfferTemplatesApi(): Promise<OfferTemplateRecord[]> {
  const res = await apiClient.get<OfferTemplateRecord[]>("/api/v1/offers/templates/");
  return res.data;
}

export async function createOfferTemplateApi(payload: {
  name: string;
  designation?: string;
  html_body: string;
  terms_and_conditions: string;
  default_probation_months?: number;
  is_default?: boolean;
}): Promise<OfferTemplateRecord> {
  const res = await apiClient.post<OfferTemplateRecord>("/api/v1/offers/templates/", payload);
  return res.data;
}

export async function fetchOffersApi(): Promise<OfferLetterStaffRecord[]> {
  const res = await apiClient.get<OfferLetterStaffRecord[]>("/api/v1/offers/");
  return res.data;
}

export async function createOfferDraftApi(payload: {
  application_id: string;
  template_id?: string | null;
  designation: string;
  work_location: string;
  joining_date: string;
  annual_ctc_inr: number;
  ctc_breakup?: Record<string, number>;
  probation_months?: number;
  validity_days?: number;
  terms_and_conditions?: string;
}): Promise<OfferLetterStaffRecord> {
  const res = await apiClient.post<OfferLetterStaffRecord>("/api/v1/offers/", payload);
  return res.data;
}

export async function updateOfferDraftApi(
  offerId: string,
  payload: Partial<{
    designation: string;
    work_location: string;
    joining_date: string;
    annual_ctc_inr: number;
    ctc_breakup: Record<string, number>;
    probation_months: number;
    validity_days: number;
    terms_and_conditions: string;
  }>
): Promise<OfferLetterStaffRecord> {
  const res = await apiClient.patch<OfferLetterStaffRecord>(`/api/v1/offers/${offerId}/`, payload);
  return res.data;
}

export async function submitOfferForApprovalApi(offerId: string): Promise<OfferLetterStaffRecord> {
  const res = await apiClient.post<OfferLetterStaffRecord>(`/api/v1/offers/${offerId}/submit/`, {});
  return res.data;
}

export async function approveOfferApi(
  offerId: string,
  sendImmediately = true
): Promise<OfferLetterStaffRecord> {
  const res = await apiClient.post<OfferLetterStaffRecord>(`/api/v1/offers/${offerId}/approve/`, {
    send_immediately: sendImmediately,
  });
  return res.data;
}

export async function sendApprovedOfferApi(offerId: string): Promise<OfferLetterStaffRecord> {
  const res = await apiClient.post<OfferLetterStaffRecord>(`/api/v1/offers/${offerId}/send/`, {});
  return res.data;
}

export async function downloadOfferPdfApi(offerId: string): Promise<Blob> {
  const res = await apiClient.get(`/api/v1/offers/${offerId}/pdf/`, { responseType: "blob" });
  return res.data as Blob;
}

export async function runOfferExpirySweepApi(): Promise<{
  reminded_count: number;
  expired_count: number;
}> {
  const res = await apiClient.post("/api/v1/offers/run-expiry-sweep/", {});
  return res.data;
}

export async function fetchNextBestCandidatesApi(
  jobId: string,
  excludeCandidateId?: string
): Promise<{ job_id: string; suggestions: NextBestCandidateRecord[] }> {
  const res = await apiClient.get(`/api/v1/offers/next-candidates/${jobId}/`, {
    params: excludeCandidateId ? { exclude_candidate_id: excludeCandidateId } : undefined,
  });
  return res.data;
}

export async function fetchOnboardingQueueApi(): Promise<OnboardingRecordItem[]> {
  const res = await apiClient.get<OnboardingRecordItem[]>("/api/v1/onboarding/");
  return res.data;
}

export async function sendJoiningRemindersApi(): Promise<{ reminded_count: number }> {
  const res = await apiClient.post("/api/v1/onboarding/send-reminders/", {});
  return res.data;
}

export async function downloadOnboardingDocApi(docId: string): Promise<Blob> {
  const res = await apiClient.get(`/api/v1/onboarding/documents/${docId}/download/`, {
    responseType: "blob",
  });
  return res.data as Blob;
}

export async function reviewOnboardingDocApi(
  docId: string,
  payload: { decision: "verified" | "rejected"; reason?: string }
): Promise<OnboardingDocumentRecord> {
  const res = await apiClient.post<OnboardingDocumentRecord>(
    `/api/v1/onboarding/documents/${docId}/review/`,
    payload
  );
  return res.data;
}

export async function confirmJoiningApi(
  onboardingId: string,
  payload: { joining_status: "joined" | "not_joined"; notes?: string }
): Promise<{ onboarding: OnboardingRecordItem; next_candidates: NextBestCandidateRecord[] }> {
  const res = await apiClient.post(`/api/v1/onboarding/${onboardingId}/joining/`, payload);
  return res.data;
}

export async function fetchClientOffersApi(): Promise<OfferClientSummaryRecord[]> {
  const res = await apiClient.get<OfferClientSummaryRecord[]>("/api/v1/client/offers/");
  return res.data;
}

export async function fetchCandidateOffersApi(): Promise<OfferLetterCandidateRecord[]> {
  const res = await apiClient.get<OfferLetterCandidateRecord[]>("/api/v1/candidate/offers/");
  return res.data;
}

export async function downloadCandidateOfferPdfApi(offerId: string): Promise<Blob> {
  const res = await apiClient.get(`/api/v1/candidate/offers/${offerId}/pdf/`, {
    responseType: "blob",
  });
  return res.data as Blob;
}

export async function beginCandidateOfferPasskeyApi(offerId: string): Promise<{
  challenge_id: string;
  options: PublicKeyCredentialRequestOptionsJSON;
}> {
  const res = await apiClient.post(`/api/v1/candidate/offers/${offerId}/passkey/options/`, {});
  return res.data;
}

export async function respondCandidateOfferApi(
  offerId: string,
  payload: {
    action: "accept" | "decline";
    challenge_id?: string;
    credential?: unknown;
    decline_reason?: string;
  }
): Promise<{ offer: OfferLetterCandidateRecord; next_candidates_count: number }> {
  const res = await apiClient.post(`/api/v1/candidate/offers/${offerId}/respond/`, payload);
  return res.data;
}

export async function fetchCandidateOnboardingApi(): Promise<OnboardingRecordItem[]> {
  const res = await apiClient.get<OnboardingRecordItem[]>("/api/v1/candidate/onboarding/");
  return res.data;
}

export async function uploadCandidateOnboardingDocApi(
  docId: string,
  formData: FormData
): Promise<OnboardingDocumentRecord> {
  const res = await apiClient.post<OnboardingDocumentRecord>(
    `/api/v1/candidate/onboarding/documents/${docId}/upload/`,
    formData
  );
  return res.data;
}

export interface AnalyticsFilterParams {
  date_from?: string;
  date_to?: string;
  job_id?: string;
  recruiter_id?: string;
  client_id?: string;
  source_code?: string;
}

export interface AnalyticsFunnelStage {
  stage: string;
  label: string;
  count: number;
}

export interface AnalyticsTopSource {
  source_code: string;
  source_name: string;
  applications: number;
  shortlisted: number;
  joined: number;
  conversion_rate_pct: number;
}

export interface AnalyticsRecruiterPerf {
  recruiter_id: string | null;
  recruiter_name: string;
  open_jobs: number;
  applications_handled: number;
  shortlisted: number;
  offers_sent: number;
  joined: number;
}

export interface AnalyticsFilterOptions {
  jobs: Array<{ id: string; title: string }>;
  recruiters: Array<{ id: string; name: string }>;
  clients: Array<{ id: string; name: string }>;
  sources: Array<{ code: string; name: string }>;
}

export interface SupersetEmbedResponse {
  mode: "mock" | "sandbox" | "live" | string;
  configured_mode: string;
  superset_url: string;
  dashboard_id: string;
  guest_token: string | null;
  refresh_interval_seconds: number;
  sql_lab_enabled: boolean;
  data_upload_enabled: boolean;
  read_only_db_role: string;
  rls_enforced: boolean;
  rls_clauses: Array<{ clause: string; dataset?: number }>;
  locked_filters: Record<string, string | boolean | null>;
  reporting_views: string[];
  notes: string;
}

export interface AnalyticsDashboardResponse {
  company_id: string;
  company_name: string;
  scope: string;
  filters: Record<string, string | boolean | null>;
  filter_options?: AnalyticsFilterOptions;
  generated_at: string;
  kpis: {
    open_jobs: number;
    applications_today: number;
    applications_this_week: number;
    total_applications: number;
    shortlisted_count: number;
    shortlist_rate_pct: number;
    aptitude_completed_count: number;
    aptitude_pass_rate_pct: number;
    interviews_today: number;
    integrity_flags_pending_review: number;
  };
  avg_scores_per_round: {
    screening_avg: number | null;
    aptitude_avg: number | null;
    round1_avg: number | null;
    round2_avg: number | null;
    hire_confidence_avg: number | null;
  };
  offers: {
    sent_total: number;
    sent: number;
    accepted: number;
    declined: number;
    expired: number;
    pending_approval: number;
  };
  joinings: {
    joined: number;
    not_joined: number;
    pending: number;
  };
  time_to_hire: {
    avg_days: number | null;
    min_days: number | null;
    max_days: number | null;
    forecast_days: number | null;
    dropoff_risk_count: number;
  };
  cost_per_hire: {
    ledger_cost_inr: number;
    source_cost_inr: number;
    total_direct_cost_inr: number;
    total_ai_cost_inr: number;
    combined_cost_inr: number;
    joined_count: number;
    cost_per_hire_inr: number | null;
    formula: string;
  };
  funnel: AnalyticsFunnelStage[];
  side_statuses: AnalyticsFunnelStage[];
  top_sources: AnalyticsTopSource[];
  recruiter_performance: AnalyticsRecruiterPerf[];
}

export interface AnalyticsReconcileCheck {
  metric: string;
  dashboard_value: number;
  source_value: number;
  matched: boolean;
}

export interface AnalyticsReconcileResponse {
  company_id: string;
  scope: string;
  database_vendor: string;
  is_reconciled: boolean;
  checked_at: string;
  checks: AnalyticsReconcileCheck[];
}

export type CostCategory =
  | "job_board"
  | "agency_fee"
  | "interviewer_cost"
  | "assessment_infra"
  | "event"
  | "other";

export interface RecruitmentCostRecord {
  id: string;
  job_id: string | null;
  job_title: string;
  source_code: string;
  category: CostCategory;
  description: string;
  amount_inr: number;
  incurred_on: string;
  recorded_by_name: string;
  created_at: string;
}

export interface RecruitmentCostCreatePayload {
  job_id?: string | null;
  source_code?: string;
  category: CostCategory;
  description: string;
  amount_inr: number;
  incurred_on?: string;
}

export interface DailySummaryTriggerResponse {
  company_id: string;
  sent_count: number;
  date: string;
}

export interface RetentionRunLogRecord {
  id: string;
  retention_days_used: number;
  recordings_purged: number;
  proctoring_clips_purged: number;
  id_photos_purged: number;
  bytes_freed: number;
  notes: string;
  triggered_by_name: string | null;
  created_at: string;
}

export interface CandidateDeletionRequestRecord {
  id: string;
  candidate_id_ref: string;
  candidate_email_hash: string;
  reason: string;
  status: string;
  files_removed_count: number;
  completed_at: string | null;
}

export interface PrivacyStatusResponse {
  recording_retention_days: number;
  retention_runs: RetentionRunLogRecord[];
  deletion_requests: CandidateDeletionRequestRecord[];
}

export async function fetchAnalyticsDashboardApi(
  filters: AnalyticsFilterParams = {}
): Promise<AnalyticsDashboardResponse> {
  const res = await apiClient.get<AnalyticsDashboardResponse>(
    "/api/v1/analytics/dashboard/",
    { params: filters }
  );
  return res.data;
}

export async function reconcileAnalyticsApi(
  filters: AnalyticsFilterParams = {}
): Promise<AnalyticsReconcileResponse> {
  const res = await apiClient.get<AnalyticsReconcileResponse>(
    "/api/v1/analytics/reconcile/",
    { params: filters }
  );
  return res.data;
}

export async function exportAnalyticsReportApi(
  exportFormat: "xlsx" | "pdf",
  filters: AnalyticsFilterParams = {}
): Promise<Blob> {
  const res = await apiClient.get<Blob>("/api/v1/analytics/export/", {
    params: { ...filters, export_format: exportFormat },
    responseType: "blob",
  });
  return res.data;
}

export async function fetchRecruitmentCostsApi(): Promise<
  RecruitmentCostRecord[]
> {
  const res = await apiClient.get<RecruitmentCostRecord[]>(
    "/api/v1/analytics/costs/"
  );
  return res.data;
}

export async function createRecruitmentCostApi(
  payload: RecruitmentCostCreatePayload
): Promise<RecruitmentCostRecord> {
  const res = await apiClient.post<RecruitmentCostRecord>(
    "/api/v1/analytics/costs/",
    payload
  );
  return res.data;
}

export async function triggerDailyManagementSummaryApi(): Promise<DailySummaryTriggerResponse> {
  const res = await apiClient.post<DailySummaryTriggerResponse>(
    "/api/v1/analytics/daily-summary/",
    {}
  );
  return res.data;
}

export async function fetchClientAnalyticsApi(
  filters: AnalyticsFilterParams = {}
): Promise<AnalyticsDashboardResponse> {
  const res = await apiClient.get<AnalyticsDashboardResponse>(
    "/api/v1/client/analytics/",
    { params: filters }
  );
  return res.data;
}

export async function fetchSupersetEmbedApi(): Promise<SupersetEmbedResponse> {
  const res = await apiClient.get<SupersetEmbedResponse>(
    "/api/v1/analytics/superset/"
  );
  return res.data;
}

export async function fetchClientSupersetEmbedApi(): Promise<SupersetEmbedResponse> {
  const res = await apiClient.get<SupersetEmbedResponse>(
    "/api/v1/client/analytics/superset/"
  );
  return res.data;
}

export async function fetchPrivacyStatusApi(): Promise<PrivacyStatusResponse> {
  const res = await apiClient.get<PrivacyStatusResponse>(
    "/api/v1/privacy/status/"
  );
  return res.data;
}

export async function triggerRetentionPurgeApi(): Promise<RetentionRunLogRecord> {
  const res = await apiClient.post<RetentionRunLogRecord>(
    "/api/v1/privacy/retention/purge/",
    {}
  );
  return res.data;
}

export async function downloadCandidateDpdpExportApi(): Promise<Blob> {
  const res = await apiClient.get<Blob>("/api/v1/candidate/privacy/export/", {
    responseType: "blob",
  });
  return res.data;
}

export async function requestCandidateDpdpDeletionApi(payload: {
  confirm: boolean;
  reason: string;
}): Promise<CandidateDeletionRequestRecord> {
  const res = await apiClient.post<CandidateDeletionRequestRecord>(
    "/api/v1/candidate/privacy/delete-request/",
    payload
  );
  return res.data;
}

export interface DeploymentReadinessCheck {
  key: string;
  label: string;
  passed: boolean;
  details: string;
}

export interface DeploymentReadinessResponse {
  generated_at: string;
  company_id: string | null;
  portal_scope: string;
  settings_module: string;
  debug_mode: boolean;
  database_vendor: string;
  pending_migrations_count: number;
  reporting_views_present?: string[];
  mysql_reporting_views_present: string[];
  scheduled_jobs: string[];
  providers?: {
    ai_provider: string;
    speech_provider: string;
    file_storage: string;
  };
  marketplace_status: IntegrationStatus;
  integrations_summary: {
    total: number;
    live_count: number;
    mock_or_sandbox_count: number;
  };
  integrations: IntegrationStatus[];
  security_controls: {
    field_encryption_configured: boolean;
    secret_key_strong: boolean;
    https_ssl_redirect: boolean;
    cors_origins_count: number;
    azure_key_vault_configured: boolean;
    app_insights_configured: boolean;
    retention_default_days: number;
  };
  artifacts: Record<string, boolean>;
  checks: DeploymentReadinessCheck[];
}

export interface MarketplaceWebhookEventRecord {
  id: string;
  company_id: string | null;
  company_slug: string | null;
  delivery_id: string;
  event_type: string;
  signature_verified: boolean;
  status: string;
  subscription_id: string;
  plan_id: string;
  created_at: string;
}

export interface SuperAdminMarketplaceEventsResponse {
  adapter_status: IntegrationStatus;
  events: MarketplaceWebhookEventRecord[];
}

export async function fetchDeploymentReadinessApi(): Promise<DeploymentReadinessResponse> {
  const res = await apiClient.get<DeploymentReadinessResponse>(
    "/api/v1/system/deployment-readiness/"
  );
  return res.data;
}

export async function fetchSuperAdminMarketplaceEventsApi(): Promise<SuperAdminMarketplaceEventsResponse> {
  const res = await apiClient.get<SuperAdminMarketplaceEventsResponse>(
    "/api/v1/superadmin/marketplace-events/"
  );
  return res.data;
}




