import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import { forwardReadinessRequest } from "@/lib/readinessProxy";

export async function GET(
  request: Request,
  ctx: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await ctx.params;
  const token = (await cookies()).get(SESSION_COOKIE)?.value ?? null;
  return forwardReadinessRequest(request, path, { token });
}
