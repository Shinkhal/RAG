export interface AdminIdentity {
  id: string;
  name: string;
  email: string;
  role: "superadmin" | "support" | "viewer";
}

export interface Overview {
  users: number;
  active_users: number;
  active_users_7d: number;
  documents: number;
  chunks: number;
  queries: number;
  queries_24h: number;
  query_activity_7d: Array<{ date: string; count: number }>;
  average_latency_ms_7d: number;
  ingest_jobs_queued: number;
  ingest_jobs_failed: number;
}

export interface AdminUser {
  id: string;
  first_name: string;
  last_name: string;
  email: string;
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
  documents: number;
  sessions: number;
  queries: number;
}

export interface Persona {
  persona_id: string;
  name: string;
  description: string | null;
  style_config: { system_prompt: string };
  intensity: number;
  sample_responses: Array<Record<string, unknown>> | null;
  is_active: boolean;
  is_system: boolean;
  created_by: string | null;
  version: number;
  created_at: string;
  updated_at: string;
}

export interface PaginatedUsers {
  data: AdminUser[];
  total: number;
}

export interface AnalyticsPoint {
  date: string;
  count: number;
}

export interface LatencyPoint {
  date: string;
  value: number;
}

export interface PersonaUsage {
  persona_id: string;
  name: string;
  count: number;
}

export interface Analytics {
  days: number;
  queries: AnalyticsPoint[];
  signups: AnalyticsPoint[];
  documents: AnalyticsPoint[];
  latency: LatencyPoint[];
  persona_usage: PersonaUsage[];
  query_cache: Record<string, number>;
  ingest_status: Record<string, number>;
  document_status: Record<string, number>;
}

export interface AuditEntry {
  id: string;
  admin_id: string | null;
  admin_email: string | null;
  action: string;
  resource_type: string;
  resource_id: string | null;
  before: Record<string, unknown> | null;
  after: Record<string, unknown> | null;
  ip: string | null;
  created_at: string;
}

export interface PaginatedAudit {
  data: AuditEntry[];
  total: number;
}

export interface FeatureFlagSetting {
  key: string;
  label: string;
  description: string;
  category: string;
  env_var: string;
  env_default: boolean;
  value: boolean;
  source: "env" | "override";
  updated_at: string | null;
  updated_by: string | null;
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number) {
    super(message);
  }
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body) headers.set("Content-Type", "application/json");
  if (init.method && !["GET", "HEAD"].includes(init.method.toUpperCase())) {
    headers.set("X-RAG-Request", "1");
  }
  const response = await fetch(`/api/v1/admin${path}`, {
    ...init,
    headers,
    credentials: "same-origin",
  });
  if (!response.ok) {
    const body = await response.json().catch(() => ({}));
    throw new ApiError(body.detail || `Request failed (${response.status})`, response.status);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

export const api = {
  login: (email: string, password: string) =>
    request<AdminIdentity>("/auth/login", { method: "POST", body: JSON.stringify({ email, password }) }),
  me: () => request<AdminIdentity>("/auth/me"),
  logout: () => request<void>("/auth/logout", { method: "POST" }),
  overview: () => request<Overview>("/stats/overview"),
  users: async (page = 1, q = ""): Promise<PaginatedUsers> => {
    const response = await fetch(`/api/v1/admin/users?page=${page}&per_page=20&q=${encodeURIComponent(q)}`, {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new ApiError(body.detail || `Request failed (${response.status})`, response.status);
    }
    return { data: await response.json(), total: Number(response.headers.get("X-Total-Count") || 0) };
  },
  updateUser: (id: string, is_active: boolean) =>
    request<AdminUser>(`/users/${encodeURIComponent(id)}`, { method: "PATCH", body: JSON.stringify({ is_active }) }),
  revokeSessions: (id: string) =>
    request<void>(`/users/${encodeURIComponent(id)}/revoke-sessions`, { method: "POST" }),
  analytics: (days: number) => request<Analytics>(`/stats/analytics?days=${days}`),
  auditLogs: async (page = 1, perPage = 50, q = "", action = ""): Promise<PaginatedAudit> => {
    const params = new URLSearchParams({ page: String(page), per_page: String(perPage), q, action });
    const response = await fetch(`/api/v1/admin/audit-logs?${params}`, {
      credentials: "same-origin",
      headers: { Accept: "application/json" },
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new ApiError(body.detail || `Request failed (${response.status})`, response.status);
    }
    return { data: await response.json(), total: Number(response.headers.get("X-Total-Count") || 0) };
  },
  download: async (path: string) => {
    const response = await fetch(`/api/v1/admin${path}`, {
      credentials: "same-origin",
      headers: { Accept: "text/csv" },
    });
    if (!response.ok) {
      const body = await response.json().catch(() => ({}));
      throw new ApiError(body.detail || `Export failed (${response.status})`, response.status);
    }
    const disposition = response.headers.get("Content-Disposition") || "";
    const match = disposition.match(/filename="?([^";]+)"?/i);
    const blob = await response.blob();
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.download = match?.[1] || path.split("/").pop() || "export.csv";
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    URL.revokeObjectURL(url);
  },
  personas: () => request<Persona[]>("/personas?per_page=100"),
  createPersona: (persona: Partial<Persona>) =>
    request<Persona>("/personas", { method: "POST", body: JSON.stringify(persona) }),
  updatePersona: (id: string, persona: Partial<Persona>) =>
    request<Persona>(`/personas/${encodeURIComponent(id)}`, { method: "PUT", body: JSON.stringify(persona) }),
  deletePersona: (id: string) =>
    request<void>(`/personas/${encodeURIComponent(id)}`, { method: "DELETE" }),
  featureFlags: () => request<FeatureFlagSetting[]>("/settings/features"),
  updateFeatureFlags: (flags: Record<string, boolean>) =>
    request<FeatureFlagSetting[]>("/settings/features", { method: "PUT", body: JSON.stringify({ flags }) }),
  resetFeatureFlag: (key: string) =>
    request<void>(`/settings/features/${encodeURIComponent(key)}`, { method: "DELETE" }),
};
