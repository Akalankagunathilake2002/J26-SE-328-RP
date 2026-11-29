"use server";

import { refresh } from "next/cache";

import { AuthServiceError, authRequestAsUser, getCurrentUser } from "@/lib/auth";

// Account settings: any logged-in user edits their own name, email and password (auth service /auth/me).

export type AccountFormState =
  | { errors?: Record<string, string>; message?: string; saved?: string; values?: Record<string, string> }
  | undefined;

const EMAIL_PATTERN = /^[^\s@]+@[^\s@]+\.[^\s@]+$/;

function read(formData: FormData, name: string): string {
  const value = formData.get(name);
  return typeof value === "string" ? value.trim() : "";
}

function secret(formData: FormData, name: string): string {
  const value = formData.get(name);
  return typeof value === "string" ? value : "";
}

function messageOf(error: unknown): string {
  return error instanceof AuthServiceError ? error.message : "Something went wrong. Please try again.";
}

export async function updateProfile(_state: AccountFormState, formData: FormData): Promise<AccountFormState> {
  const user = await getCurrentUser();
  if (!user) return { message: "Your session has ended. Log in again." };
  const values = { fullName: read(formData, "fullName"), email: read(formData, "email").toLowerCase() };
  const currentPassword = secret(formData, "currentPassword");
  const emailChanged = values.email !== user.email.toLowerCase();

  const errors: Record<string, string> = {};
  if (values.fullName.length < 2) errors.fullName = "Enter your name (at least 2 characters).";
  if (!EMAIL_PATTERN.test(values.email)) errors.email = "Enter an email address.";
  if (emailChanged && !currentPassword) errors.currentPassword = "Enter your current password to change your email.";
  if (Object.keys(errors).length) return { errors, values };

  try {
    await authRequestAsUser("/auth/me", {
      method: "PATCH",
      body: JSON.stringify({
        full_name: values.fullName,
        email: values.email,
        current_password: emailChanged ? currentPassword : undefined,
      }),
    });
  } catch (error) {
    const message = messageOf(error);
    if (/current password/i.test(message)) return { errors: { currentPassword: message }, values };
    if (/already exists/i.test(message)) return { errors: { email: message }, values };
    return { message, values };
  }
  refresh();
  return { saved: emailChanged ? "Saved. Use your new email the next time you log in." : "Your profile is saved.", values };
}

export async function changePassword(_state: AccountFormState, formData: FormData): Promise<AccountFormState> {
  const currentPassword = secret(formData, "currentPassword");
  const newPassword = secret(formData, "newPassword");
  const confirmPassword = secret(formData, "confirmPassword");

  const errors: Record<string, string> = {};
  if (!currentPassword) errors.currentPassword = "Enter your current password.";
  if (newPassword.length < 8) errors.newPassword = "Use at least 8 characters.";
  else if (newPassword === currentPassword) errors.newPassword = "Choose a password different from your current one.";
  if (confirmPassword !== newPassword) errors.confirmPassword = "The passwords don't match.";
  if (Object.keys(errors).length) return { errors };

  try {
    await authRequestAsUser("/auth/me/password", {
      method: "POST",
      body: JSON.stringify({ current_password: currentPassword, new_password: newPassword }),
    });
  } catch (error) {
    const message = messageOf(error);
    if (/current password/i.test(message)) return { errors: { currentPassword: message } };
    return { message };
  }
  return { saved: "Your password is changed. Use the new one the next time you log in." };
}
