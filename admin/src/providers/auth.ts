import type { AuthProvider } from "@refinedev/core";
import { api, ApiError } from "../api";

export const authProvider: AuthProvider = {
  login: async ({ email, password }) => {
    try {
      await api.login(String(email), String(password));
      return { success: true, redirectTo: "/admin" };
    } catch (error) {
      return { success: false, error: { name: "LoginError", message: error instanceof Error ? error.message : "Sign in failed" } };
    }
  },
  logout: async () => {
    try {
      await api.logout();
    } catch {
      // Clear the local UI session regardless; server session expires on its own.
    }
    return { success: true, redirectTo: "/admin/login" };
  },
  check: async () => {
    try {
      await api.me();
      return { authenticated: true };
    } catch (error) {
      if (error instanceof ApiError && error.status === 401) {
        return { authenticated: false, logout: true, redirectTo: "/admin/login" };
      }
      // Do not render protected pages unless the server confirms the session.
      return { authenticated: false, redirectTo: "/admin/login" };
    }
  },
  getIdentity: async () => {
    const identity = await api.me();
    return { id: identity.id, name: identity.name, email: identity.email, role: identity.role };
  },
  onError: async (error) => {
    if (error instanceof ApiError && error.status === 401) {
      return { logout: true, redirectTo: "/admin/login" };
    }
    if (error instanceof ApiError && error.status === 403) {
      return { logout: false, error };
    }
    return {};
  },
};
