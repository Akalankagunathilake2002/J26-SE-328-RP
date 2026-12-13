import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";

// Signalling for watching an interview live (lib/liveInterview.ts), passed to the interview service with the
// user's session token. The service decides who may host (the candidate) and watch (the company).
const API_GATEWAY_URL = process.env.API_GATEWAY_URL ?? "http://localhost:8080";

async function forward(id: string, path: string, init: RequestInit = {}): Promise<Response> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return Response.json({ detail: "Your session has ended. Log in again." }, { status: 401 });
  try {
    const res = await fetch(`${API_GATEWAY_URL}/api/v1/interview/invitations/${encodeURIComponent(id)}/live${path}`, {
      ...init,
      cache: "no-store",
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
    });
    return new Response(await res.text(), { status: res.status, headers: { "Content-Type": "application/json" } });
  } catch {
    return Response.json({ detail: "The interview service can't be reached right now." }, { status: 503 });
  }
}

const notFound = () => Response.json({ detail: "Not found" }, { status: 404 });

export async function GET(request: Request, ctx: RouteContext<"/api/interview-live/[id]/[action]">) {
  const { id, action } = await ctx.params;
  if (action === "status") return forward(id, "");
  if (action === "answer")
    return forward(id, `/watch/${encodeURIComponent(new URL(request.url).searchParams.get("viewer") ?? "-")}`);
  return notFound();
}

export async function POST(request: Request, ctx: RouteContext<"/api/interview-live/[id]/[action]">) {
  const { id, action } = await ctx.params;
  if (action !== "host" && action !== "watch") return notFound();
  return forward(id, `/${action}`, { method: "POST", body: await request.text() });
}
