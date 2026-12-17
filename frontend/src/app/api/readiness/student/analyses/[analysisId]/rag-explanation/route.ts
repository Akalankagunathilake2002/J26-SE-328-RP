import { cookies } from "next/headers";

import { getCurrentUser, SESSION_COOKIE } from "@/lib/auth";
import { forwardStudentReadinessRequest } from "@/lib/studentProxy";

export async function GET(
  request: Request,
  ctx: { params: Promise<{ analysisId: string }> },
): Promise<Response> {
  const [{ analysisId }, cookieStore, user] = await Promise.all([
    ctx.params,
    cookies(),
    getCurrentUser(),
  ]);
  const token = cookieStore.get(SESSION_COOKIE)?.value ?? null;
  const url = new URL(request.url);
  const qs = url.searchParams.toString();
  return forwardStudentReadinessRequest(
    "GET",
    `analyses/${encodeURIComponent(analysisId)}/rag-explanation${qs ? `?${qs}` : ""}`,
    { token, userId: user?.id },
  );
}

export async function POST(
  request: Request,
  ctx: { params: Promise<{ analysisId: string }> },
): Promise<Response> {
  const [{ analysisId }, cookieStore, user, body] = await Promise.all([
    ctx.params,
    cookies(),
    getCurrentUser(),
    request.json().catch(() => ({})),
  ]);
  const token = cookieStore.get(SESSION_COOKIE)?.value ?? null;
  return forwardStudentReadinessRequest(
    "POST",
    `analyses/${encodeURIComponent(analysisId)}/rag-explanation`,
    { token, userId: user?.id },
    JSON.stringify(body),
  );
}
