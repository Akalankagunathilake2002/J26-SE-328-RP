import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import { forwardSsksRequest } from "@/lib/ssksProxy";

async function proxyWithSession(
  request: Request,
  ctx: { params: Promise<{ path: string[] }> },
): Promise<Response> {
  const { path } = await ctx.params;
  const token = (await cookies()).get(SESSION_COOKIE)?.value ?? null;
  return forwardSsksRequest(request, path, { token });
}

export async function GET(request: Request, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyWithSession(request, ctx);
}

export async function POST(request: Request, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyWithSession(request, ctx);
}

export async function PUT(request: Request, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyWithSession(request, ctx);
}

export async function PATCH(request: Request, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyWithSession(request, ctx);
}

export async function DELETE(request: Request, ctx: { params: Promise<{ path: string[] }> }) {
  return proxyWithSession(request, ctx);
}
