"use server";

import { AuthServiceError, requestPasswordReset, resetPasswordWithToken } from "@/lib/auth";

// Forgot password: email a reset link, then set a new password from it (auth service /auth/password/*).

export type ResetFormState =
  | { errors?: Record<string, string>; message?: string; done?: boolean; values?: { email?: string } }
  | undefined;

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function read(formData: FormData, name: string): string {
  const value = formData.get(name);
  return typeof value === "string" ? value : "";
}

function messageFor(error: unknown): string {
  return error instanceof AuthServiceError ? error.message : "Something went wrong. Please try again.";
}

export async function forgotPassword(_state: ResetFormState, formData: FormData): Promise<ResetFormState> {
  const email = read(formData, "email").trim();
  if (!EMAIL_PATTERN.test(email)) return { errors: { email: "Enter the email you log in with." }, values: { email } };
  try {
    await requestPasswordReset(email);
  } catch (error) {
    return { message: messageFor(error), values: { email } };
  }
  return { done: true, values: { email } };
}

export async function resetPassword(_state: ResetFormState, formData: FormData): Promise<ResetFormState> {
  const token = read(formData, "token");
  const password = read(formData, "password");
  const confirmPassword = read(formData, "confirmPassword");
  const errors: Record<string, string> = {};
  if (password.length < 8) errors.password = "Use at least 8 characters.";
  if (confirmPassword !== password) errors.confirmPassword = "Passwords don't match.";
  if (!token) return { message: "This reset link is incomplete. Open the link from the email again." };
  if (Object.keys(errors).length) return { errors };
  try {
    await resetPasswordWithToken(token, password);
  } catch (error) {
    return { message: messageFor(error) };
  }
  return { done: true };
}
