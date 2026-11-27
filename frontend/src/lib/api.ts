import axios from "axios";

export const apiBaseUrl = import.meta.env.VITE_API_BASE_URL || "";

export const apiClient = axios.create({
  baseURL: apiBaseUrl,
  timeout: 8000,
  headers: {
    "Content-Type": "application/json",
  },
});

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

export async function fetchSystemStatus(): Promise<SystemStatusResponse> {
  const response = await apiClient.get<SystemStatusResponse>("/api/v1/system/status/");
  return response.data;
}
