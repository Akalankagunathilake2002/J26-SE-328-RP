import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";

// Scheduled-interview recordings, passed through to the interview service with the user's session token:
// the candidate's browser uploads (POST), the company's dashboard plays it (GET, with byte ranges so the
// video can seek). The interview service decides who may do what; the file itself never leaves Skillaro.
const API_GATEWAY_URL = process.env.API_GATEWAY_URL ?? "http://localhost:8080";

async function token(): Promise<string | null> {
  return (await cookies()).get(SESSION_COOKIE)?.value ?? null;
}

const target = (id: string, search = "") =>
  `${API_GATEWAY_URL}/api/v1/interview/invitations/${encodeURIComponent(id)}/recording${search}`;

export async function POST(request: Request, ctx: RouteContext<"/api/interview-recordings/[id]">) {
  const { id } = await ctx.params;
  const t = await token();
  if (!t) return Response.json({ detail: "Your session has ended. Log in again." }, { status: 401 });
  const seconds = new URL(request.url).searchParams.get("seconds") ?? "0";
  const res = await fetch(target(id, `?seconds=${encodeURIComponent(seconds)}`), {
    method: "POST",
    headers: {
      Authorization: `Bearer ${t}`,
      "Content-Type": request.headers.get("content-type") ?? "application/octet-stream",
    },
    body: request.body,
    // @ts-expect-error -- Node's fetch needs this to stream a request body
    duplex: "half",
  });
  return new Response(res.body, { status: res.status, headers: { "Content-Type": res.headers.get("content-type") ?? "application/json" } });
}

export async function GET(request: Request, ctx: RouteContext<"/api/interview-recordings/[id]">) {
  const { id } = await ctx.params;
  const t = await token();
  if (!t) return new Response("Log in to watch this recording.", { status: 401 });
  const headers: Record<string, string> = { Authorization: `Bearer ${t}` };
  const range = request.headers.get("range");
  if (range) headers.Range = range;
  const res = await fetch(target(id), { headers, cache: "no-store" });
  const out = new Headers({ "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff" });
  for (const h of ["content-type", "content-length", "content-range", "accept-ranges"]) {
    const v = res.headers.get(h);
    if (v) out.set(h, v);
  }
  return new Response(res.body, { status: res.status, headers: out });
}
