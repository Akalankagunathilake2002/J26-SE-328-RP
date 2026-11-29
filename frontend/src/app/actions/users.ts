"use server";

import { refresh } from "next/cache";

import { AuthServiceError, getCurrentUser } from "@/lib/auth";
import { adminUsersFetch, type Role } from "@/lib/adminUsers";

// User management actions for the admin dashboard. Each checks the role here too; the auth service also
// refuses non-admins and protects against locking every admin out.

export type Result = { error?: string; password?: string };
export type CreateState = { errors?: Record<string, string>; message?: string; created?: string; values?: Record<string, string> } | undefined;

const ROLE_VALUES: Role[] = ["user", "hr", "admin"];
const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

async function asAdmin<T>(run: () => Promise<T>): Promise<T | Result> {
  const user = await getCurrentUser();
  if (user?.role !== "admin") return { error: "Only admins can do this." };
  try {
    return await run();
  } catch (error) {
    return { error: error instanceof AuthServiceError ? error.message : "Something went wrong. Please try again." };
  }
}

/** A readable temporary password, shown once to the admin to pass on */
function temporaryPassword(): string {
  const words = ["river", "maple", "cobalt", "lantern", "orbit", "harbor", "willow", "summit", "ember", "atlas"];
  const bytes = crypto.getRandomValues(new Uint32Array(3));
  return `${words[bytes[0] % words.length]}-${words[bytes[1] % words.length]}-${(bytes[2] % 9000) + 1000}`;
}

export async function setUserRole(userId: string, role: Role): Promise<Result> {
  if (!ROLE_VALUES.includes(role)) return { error: "Unknown role." };
  const result = await asAdmin(() =>
    adminUsersFetch(`/${encodeURIComponent(userId)}`, { method: "PATCH", body: JSON.stringify({ role }) }),
  );
  if ("error" in (result as Result)) return result as Result;
  refresh();
  return {};
}

/** Sets a new temporary password and returns it so the admin can pass it on */
export async function resetUserPassword(userId: string): Promise<Result> {
  const password = temporaryPassword();
  const result = await asAdmin(() =>
    adminUsersFetch(`/${encodeURIComponent(userId)}/password`, { method: "POST", body: JSON.stringify({ password }) }),
  );
  if ("error" in (result as Result)) return result as Result;
  return { password };
}

export async function deleteUser(userId: string): Promise<Result> {
  const result = await asAdmin(() => adminUsersFetch(`/${encodeURIComponent(userId)}`, { method: "DELETE" }));
  if ("error" in (result as Result)) return result as Result;
  refresh();
  return {};
}

export async function createUser(_state: CreateState, formData: FormData): Promise<CreateState> {
  const read = (name: string) => {
    const v = formData.get(name);
    return typeof v === "string" ? v.trim() : "";
  };
  const values = { fullName: read("fullName"), email: read("email"), role: read("role") || "user" };
  const password = formData.get("password");
  const errors: Record<string, string> = {};
  if (values.fullName.length < 2) errors.fullName = "Enter their name.";
  if (!EMAIL_PATTERN.test(values.email)) errors.email = "Enter an email address.";
  if (typeof password !== "string" || password.length < 8) errors.password = "Use at least 8 characters.";
  if (!ROLE_VALUES.includes(values.role as Role)) errors.role = "Choose a role.";
  if (Object.keys(errors).length) return { errors, values };

  const result = await asAdmin(() =>
    adminUsersFetch("", {
      method: "POST",
      body: JSON.stringify({ full_name: values.fullName, email: values.email, password, role: values.role }),
    }),
  );
  if ("error" in (result as Result)) return { message: (result as Result).error, values };
  refresh();
  return { created: values.email };
}
