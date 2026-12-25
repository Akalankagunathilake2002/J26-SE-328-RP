import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";

// The student's own learning endpoints (Edu Assistant, progress, analytics), passed to the learning service
// with their session token: the httpOnly cookie never reaches browser code, and the service takes the student
// from the token, not from the request. Responses are streamed, so the chat's server-sent events still arrive
// as they're written.
//   /api/learner/learning/edu/...            -> /api/v1/learning/edu/...
//   /api/learner/progress/{student}          -> /api/v1/progress/{student}
//   /api/learner/analytics/student-progress/{student}
const API_GATEWAY_URL = process.env.API_GATEWAY_URL ?? "http://localhost:8080";
const ALLOWED = [["learning", "edu"], ["progress"], ["analytics", "student-progress"]];

function target(request: Request, path: string[]): string | null {
  if (!path.length || path.some((s) => !s || s === "." || s === ".." || s.includes("\\"))) return null;
  if (!ALLOWED.some((prefix) => prefix.every((p, i) => path[i] === p))) return null;
  const search = new URL(request.url).search;
  return `${API_GATEWAY_URL.replace(/\/$/, "")}/api/v1/${path.map(encodeURIComponent).join("/")}${search}`;
}

async function forward(request: Request, path: string[]): Promise<Response> {
  const url = target(request, path);
  if (!url) return Response.json({ detail: "Not found" }, { status: 404 });
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return Response.json({ detail: "Your session has ended. Log in again." }, { status: 401 });

  const headers: Record<string, string> = { Authorization: `Bearer ${token}` };
  const accept = request.headers.get("accept");
  if (accept) headers.Accept = accept;
  let body: string | undefined;
  if (request.method === "POST") {
    headers["Content-Type"] = "application/json";
    body = await request.text();
  }
  try {
    const upstream = await fetch(url, { method: request.method, headers, body, cache: "no-store", signal: request.signal });
    const out = new Headers({ "Cache-Control": "private, no-store" });
    const type = upstream.headers.get("content-type");
    if (type) out.set("Content-Type", type);
    if (type?.includes("text/event-stream")) out.set("X-Accel-Buffering", "no");
    return new Response(upstream.body, { status: upstream.status, headers: out });
  } catch {
    return Response.json({ detail: "The learning service can't be reached right now." }, { status: 503 });
  }
}

export async function GET(request: Request, ctx: RouteContext<"/api/learner/[...path]">) {
  return forward(request, (await ctx.params).path);
}

export async function POST(request: Request, ctx: RouteContext<"/api/learner/[...path]">) {
  return forward(request, (await ctx.params).path);
}
