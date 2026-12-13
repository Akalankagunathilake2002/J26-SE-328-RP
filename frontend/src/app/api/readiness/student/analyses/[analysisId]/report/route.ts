import { cookies } from "next/headers";

import { getCurrentUser, SESSION_COOKIE } from "@/lib/auth";
import { forwardStudentReadinessRequest } from "@/lib/studentProxy";

export async function GET(
  _request: Request,
  ctx: { params: Promise<{ analysisId: string }> },
): Promise<Response> {
  const [{ analysisId }, cookieStore, user] = await Promise.all([
    ctx.params,
    cookies(),
    getCurrentUser(),
  ]);
  const token = cookieStore.get(SESSION_COOKIE)?.value ?? null;
  return forwardStudentReadinessRequest(
    "GET",
    `analyses/${encodeURIComponent(analysisId)}/report`,
    { token, userId: user?.id },
  );
}
