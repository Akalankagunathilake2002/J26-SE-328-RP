import "server-only";

import type { Tone } from "@/components/jobs/ui";
import { authRequestAsUser } from "@/lib/auth";

// Scheduled interviews (interview service /api/v1/interview/invitations), called by the Next.js server with
// the user's own session token. Companies schedule them; candidates start them; companies read the report.

export type InvitationStatus = "scheduled" | "open" | "in_progress" | "completed" | "missed" | "cancelled";

export type Invitation = {
  id: string;
  application_id: string;
  company_name: string;
  company_email: string | null;
  candidate_name: string;
  candidate_email: string;
  job_title: string;
  target_role: string;
  experience_level: string;
  duration_minutes: number;
  scheduled_at: string;
  note: string | null;
  meet_link: string | null;
  status: InvitationStatus;
  session_id: string | null;
  interview_url: string;
  /** The interview's recording is stored; only the company that scheduled it can watch it */
  has_recording: boolean;
  recording_seconds: number | null;
};

export const INVITATION_STATUS: Record<InvitationStatus, { label: string; tone: Tone }> = {
  scheduled: { label: "Scheduled", tone: "purple" },
  open: { label: "Open now", tone: "amber" },
  in_progress: { label: "In progress", tone: "amber" },
  completed: { label: "Completed", tone: "green" },
  missed: { label: "Missed", tone: "red" },
  cancelled: { label: "Cancelled", tone: "grey" },
};

const BASE = "/api/v1/interview/invitations";
const API_GATEWAY_URL = process.env.API_GATEWAY_URL ?? "http://localhost:8080";

export async function invitationsFor(applicationId: string): Promise<Invitation[]> {
  return (await authRequestAsUser(`${BASE}?application_id=${encodeURIComponent(applicationId)}`)).json();
}

export async function myInvitations(): Promise<Invitation[]> {
  return (await authRequestAsUser(`${BASE}/mine`)).json();
}

export async function getInvitation(id: string): Promise<Invitation> {
  return (await authRequestAsUser(`${BASE}/${encodeURIComponent(id)}`)).json();
}

export async function invitationReport(id: string) {
  return (await authRequestAsUser(`${BASE}/${encodeURIComponent(id)}/report`)).json();
}

/** Roles the interview question bank covers (the AI interview's role), public */
export async function interviewRoles(): Promise<string[]> {
  try {
    const res = await fetch(`${API_GATEWAY_URL}/api/v1/interview/roles`, { cache: "no-store" });
    if (!res.ok) return [];
    return ((await res.json()) as { role: string }[]).map((r) => r.role);
  } catch {
    return [];
  }
}

/** "Tuesday 2 December, 10:30 AM" in Sri Lanka time */
export function interviewTime(iso: string): string {
  return new Date(iso).toLocaleString("en-GB", {
    weekday: "long",
    day: "numeric",
    month: "long",
    hour: "numeric",
    minute: "2-digit",
    hour12: true,
    timeZone: "Asia/Colombo",
  });
}
