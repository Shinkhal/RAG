import type { DataProvider } from "@refinedev/core";
import { api } from "../api";

async function adminFetch<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Accept", "application/json");
  if (init.body) headers.set("Content-Type", "application/json");
  if (init.method && !["GET", "HEAD"].includes(init.method.toUpperCase())) {
    headers.set("X-RAG-Request", "1");
  }
  const response = await fetch(`/api/v1/admin${path}`, { ...init, headers, credentials: "same-origin" });
  if (!response.ok) throw new Error(`Request failed (${response.status})`);
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}

const provider = {
  getApiUrl: () => "/api/v1/admin",
  getList: async ({ resource }: { resource: string }) => {
    if (resource === "users") {
      const result = await api.users();
      return { data: result.data, total: result.total };
    }
    if (resource === "personas") {
      const data = await api.personas();
      return { data, total: data.length };
    }
    return { data: [], total: 0 };
  },
  getOne: async ({ resource, id }: { resource: string; id: string | number }) => {
    if (resource === "users") {
      const data = await adminFetch(`/users/${encodeURIComponent(String(id))}`);
      return { data };
    }
    if (resource === "personas") {
      const data = (await api.personas()).find((persona) => persona.persona_id === id);
      if (!data) throw new Error("Persona not found");
      return { data };
    }
    throw new Error(`Unsupported resource: ${resource}`);
  },
  create: async ({ resource, variables }: { resource: string; variables: unknown }) => {
    if (resource === "personas") return { data: await api.createPersona(variables as never) };
    throw new Error(`Unsupported create resource: ${resource}`);
  },
  update: async ({ resource, id, variables }: { resource: string; id: string | number; variables: unknown }) => {
    if (resource === "personas") return { data: await api.updatePersona(String(id), variables as never) };
    if (resource === "users") {
      return { data: await api.updateUser(String(id), Boolean((variables as { is_active: boolean }).is_active)) };
    }
    throw new Error(`Unsupported update resource: ${resource}`);
  },
  deleteOne: async ({ resource, id }: { resource: string; id: string | number }) => {
    if (resource === "personas") await api.deletePersona(String(id));
    else throw new Error(`Unsupported delete resource: ${resource}`);
    return { data: { id } };
  },
  getMany: async ({ resource, ids }: { resource: string; ids: Array<string | number> }) => {
    if (resource === "personas") {
      const data = (await api.personas()).filter((persona) => ids.includes(persona.persona_id));
      return { data };
    }
    return { data: [] };
  },
  custom: async ({ url, method = "get", payload }: { url: string; method?: string; payload?: unknown }) => {
    const response = await fetch(url, {
      method: method.toUpperCase(),
      credentials: "same-origin",
      headers: {
        Accept: "application/json",
        ...(payload ? { "Content-Type": "application/json" } : {}),
        ...(!["get", "head"].includes(method.toLowerCase()) ? { "X-RAG-Request": "1" } : {}),
      },
      body: payload ? JSON.stringify(payload) : undefined,
    });
    if (!response.ok) throw new Error(`Request failed (${response.status})`);
    return { data: response.status === 204 ? null : await response.json() };
  },
} as unknown as DataProvider;

export const dataProvider = provider;
