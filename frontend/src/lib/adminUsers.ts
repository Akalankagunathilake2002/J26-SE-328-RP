import "server-only";

import { cookies } from "next/headers";

import { AuthServiceError, SESSION_COOKIE, type User } from "@/lib/auth";

// User management (admin dashboard): the auth service's /auth/admin/users routes, called by the Next.js
// server with the admin's own session token. The auth service checks the role again on every call.
const API_GATEWAY_URL = process.env.API_GATEWAY_URL ?? "http://localhost:8080";

export type Role = "user" | "hr" | "admin";

export const ROLES: { value: Role; label: string; plural: string; hint: string }[] = [
  { value: "user", label: "Student", plural: "Students", hint: "Learns, practises interviews, applies for jobs" },
  { value: "hr", label: "Company", plural: "Companies", hint: "Posts jobs and sees applicants" },
  { value: "admin", label: "Admin", plural: "Admins", hint: "Manages Skillaro, including users" },
];

export type UserList = { users: User[]; total: number; counts: Partial<Record<Role, number>> };

export async function adminUsersFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) throw new AuthServiceError("Your session has ended. Log in again.");
  let response: Response;
  try {
    response = await fetch(`${API_GATEWAY_URL}/auth/admin/users${path}`, {
      ...init,
      cache: "no-store",
      headers: { "Content-Type": "application/json", Authorization: `Bearer ${token}`, ...init.headers },
    });
  } catch {
    throw new AuthServiceError("We can't reach the sign-in service right now. Please try again shortly.");
  }
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    const detail = body?.detail;
    throw new AuthServiceError(
      typeof detail === "string"
        ? detail
        : Array.isArray(detail) && typeof detail[0]?.msg === "string"
          ? detail[0].msg
          : response.status === 403
            ? "Admins only."
            : "Something went wrong. Please try again.",
    );
  }
  return response;
}

export async function listUsers(params: { q?: string; role?: Role; limit: number; offset: number }): Promise<UserList> {
  const search = new URLSearchParams({ limit: String(params.limit), offset: String(params.offset) });
  if (params.q) search.set("q", params.q);
  if (params.role) search.set("role", params.role);
  return (await adminUsersFetch(`?${search}`)).json();
}
