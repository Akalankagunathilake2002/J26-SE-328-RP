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
  const reqUrl = new URL(request.url);
  const rawDisposition = (reqUrl.searchParams.get("disposition") || "inline").trim().toLowerCase();
  if (rawDisposition !== "inline" && rawDisposition !== "attachment") {
    return Response.json(
      { detail: "disposition must be 'inline' or 'attachment'." },
      { status: 400, headers: { "Cache-Control": "no-store" } },
    );
  }

  const query = new URLSearchParams({ disposition: rawDisposition });
  const explicitName = (reqUrl.searchParams.get("student_name") || "").trim();
  const resolvedName = explicitName || (user?.full_name || "").trim();
  if (resolvedName) {
    query.set("student_name", resolvedName);
  }

  return forwardStudentReadinessRequest(
    "GET",
    `analyses/${encodeURIComponent(analysisId)}/report/pdf?${query.toString()}`,
    { token, userId: user?.id },
  );
}
