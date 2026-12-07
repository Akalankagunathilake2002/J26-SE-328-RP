import type { NextRequest } from "next/server";

import { JobsError, jobsFetch } from "@/lib/jobs";

// The job form's look-ups while the company types: role search, skill search, and what employers ask for in a
// role. The browser calls these; the Next.js server passes them to C01 with the session's token. Only GET, and
// only these three (C01 checks that the caller is a company).
const KINDS = new Set(["roles", "skill-search", "market"]);

export async function GET(request: NextRequest, ctx: { params: Promise<{ kind: string }> }) {
  const { kind } = await ctx.params;
  if (!KINDS.has(kind)) return Response.json({ detail: "Not found." }, { status: 404 });
  const query = request.nextUrl.searchParams.toString();
  try {
    const response = await jobsFetch(`/company/${kind}${query ? `?${query}` : ""}`);
    return Response.json(await response.json(), { headers: { "Cache-Control": "no-store" } });
  } catch (error) {
    const status = error instanceof JobsError ? error.status : 500;
    const detail = error instanceof JobsError ? error.message : "Something went wrong. Please try again.";
    return Response.json({ detail }, { status });
  }
}
