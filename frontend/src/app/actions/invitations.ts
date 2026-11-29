"use server";

import { refresh } from "next/cache";

import { AuthServiceError, authRequestAsUser, getCurrentUser } from "@/lib/auth";

// Scheduled interviews: a company schedules one for an applicant, cancels it; the candidate starts it.

export type ScheduleState =
  | { errors?: Record<string, string>; message?: string; scheduled?: string; values?: Record<string, string> }
  | undefined;
export type Result = { error?: string };
export type StartResult = {
  error?: string;
  session?: { session_id: string; student_id: string; target_role: string; experience_level: string; duration_minutes: number };
};

const LEVELS = ["Entry Level", "Mid Level", "Senior Level"];
const BASE = "/api/v1/interview/invitations";

function read(formData: FormData, name: string): string {
  const value = formData.get(name);
  return typeof value === "string" ? value.trim() : "";
}

function messageOf(error: unknown): string {
  return error instanceof AuthServiceError ? error.message : "Something went wrong. Please try again.";
}

export async function scheduleInterview(_state: ScheduleState, formData: FormData): Promise<ScheduleState> {
  const user = await getCurrentUser();
  if (user?.role !== "hr") return { message: "Only company accounts can schedule interviews." };
  const values = {
    applicationId: read(formData, "applicationId"),
    date: read(formData, "date"),
    time: read(formData, "time"),
    duration: read(formData, "duration") || "25",
    role: read(formData, "role"),
    level: read(formData, "level") || "Entry Level",
    note: read(formData, "note"),
  };
  const errors: Record<string, string> = {};
  if (!/^\d{4}-\d{2}-\d{2}$/.test(values.date)) errors.date = "Choose a date.";
  if (!/^\d{2}:\d{2}$/.test(values.time)) errors.time = "Choose a time.";
  if (!values.role) errors.role = "Choose the role the AI interview is for.";
  if (!LEVELS.includes(values.level)) errors.level = "Choose a level.";
  const duration = Number(values.duration);
  if (!(duration >= 10 && duration <= 60)) errors.duration = "Choose a length.";
  // The company picks the time in Sri Lanka time (UTC+05:30, no daylight saving)
  const scheduledAt = `${values.date}T${values.time}:00+05:30`;
  if (!errors.date && !errors.time && Date.parse(scheduledAt) < Date.now() + 5 * 60_000)
    errors.time = "Choose a time at least 5 minutes from now.";
  if (Object.keys(errors).length) return { errors, values };

  try {
    await authRequestAsUser(BASE, {
      method: "POST",
      body: JSON.stringify({
        application_id: values.applicationId,
        scheduled_at: scheduledAt,
        duration_minutes: duration,
        target_role: values.role,
        experience_level: values.level,
        note: values.note || null,
      }),
    });
  } catch (error) {
    return { message: messageOf(error), values };
  }
  refresh();
  return { scheduled: `${values.date} ${values.time}` };
}

export async function cancelInvitation(id: string): Promise<Result> {
  try {
    await authRequestAsUser(`${BASE}/${encodeURIComponent(id)}/cancel`, { method: "POST" });
  } catch (error) {
    return { error: messageOf(error) };
  }
  refresh();
  return {};
}

/** The candidate starts (or resumes) their scheduled AI interview; returns the interview session to run */
export async function startInvitedInterview(id: string): Promise<StartResult> {
  try {
    const res = await authRequestAsUser(`${BASE}/${encodeURIComponent(id)}/start`, { method: "POST" });
    return { session: await res.json() };
  } catch (error) {
    return { error: messageOf(error) };
  }
}
