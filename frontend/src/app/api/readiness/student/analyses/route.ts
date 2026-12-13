import { cookies } from "next/headers";

import { getCurrentUser, SESSION_COOKIE } from "@/lib/auth";
import { forwardStudentReadinessRequest } from "@/lib/studentProxy";

export async function GET(request: Request): Promise<Response> {
  const [cookieStore, user] = await Promise.all([cookies(), getCurrentUser()]);
  const token = cookieStore.get(SESSION_COOKIE)?.value ?? null;
  if (!token || !user?.id) {
    return Response.json({ detail: "Your session has ended. Log in again." }, { status: 401 });
  }
  const url = new URL(request.url);
  const params = new URLSearchParams(url.search);
  params.set("user_id", user.id);
  return forwardStudentReadinessRequest("GET", `analyses?${params.toString()}`, {
    token,
    userId: user.id,
  });
}

export async function POST(request: Request): Promise<Response> {
  const [cookieStore, user] = await Promise.all([cookies(), getCurrentUser()]);
  const token = cookieStore.get(SESSION_COOKIE)?.value ?? null;
  if (!token || !user?.id) {
    return Response.json({ detail: "Your session has ended. Log in again." }, { status: 401 });
  }

  let bodyObj: Record<string, unknown>;
  try {
    bodyObj = (await request.json()) as Record<string, unknown>;
  } catch {
    return Response.json({ detail: "Invalid JSON payload." }, { status: 400 });
  }

  // Always pin user_id to the authenticated session user.
  const pinnedPayload = JSON.stringify({ ...bodyObj, user_id: user.id });
  return forwardStudentReadinessRequest(
    "POST",
    "analyses",
    { token, userId: user.id },
    pinnedPayload,
  );
}
