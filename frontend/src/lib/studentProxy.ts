// Server-side request forwarding helpers for authenticated student C02 & C03 routes.

const DEFAULT_GATEWAY_URL = "http://localhost:8080";

export interface StudentProxyOptions {
  token: string | null | undefined;
  userId: string | null | undefined;
  gatewayUrl?: string;
  fetchImpl?: typeof fetch;
}

export async function forwardStudentC02Request(
  method: "GET" | "PUT",
  subPath: "" | "/proficiency",
  options: StudentProxyOptions,
  rawBody?: string,
): Promise<Response> {
  const token = options.token?.trim();
  const userId = options.userId?.trim();
  if (!token || !userId) {
    return Response.json(
      { detail: "Your session has ended. Log in again." },
      { status: 401, headers: { "Cache-Control": "no-store" } },
    );
  }

  const base = (options.gatewayUrl ?? process.env.API_GATEWAY_URL ?? DEFAULT_GATEWAY_URL).replace(
    /\/$/,
    "",
  );
  const targetUrl = `${base}/api/v1/profile/users/${encodeURIComponent(userId)}${subPath}`;
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
  };
  if (method === "PUT") {
    headers["Content-Type"] = "application/json";
  }

  const fetchFn = options.fetchImpl ?? fetch;
  try {
    const upstream = await fetchFn(targetUrl, {
      method,
      headers,
      body: method === "PUT" ? rawBody : undefined,
      cache: "no-store",
    });
    const outHeaders = new Headers({ "Cache-Control": "private, no-store" });
    const ct = upstream.headers.get("content-type");
    if (ct) outHeaders.set("Content-Type", ct);
    const cd = upstream.headers.get("content-disposition");
    if (cd) outHeaders.set("Content-Disposition", cd);
    const payload = await upstream.arrayBuffer();
    return new Response(payload, { status: upstream.status, headers: outHeaders });
  } catch {
    return Response.json(
      { detail: "Unable to reach the Skill Profile service (C02)." },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
}

export async function forwardStudentReadinessRequest(
  method: "GET" | "POST",
  pathWithQuery: string,
  options: StudentProxyOptions,
  rawBody?: string,
): Promise<Response> {
  const token = options.token?.trim();
  const userId = options.userId?.trim();
  if (!token || !userId) {
    return Response.json(
      { detail: "Your session has ended. Log in again." },
      { status: 401, headers: { "Cache-Control": "no-store" } },
    );
  }

  const base = (options.gatewayUrl ?? process.env.API_GATEWAY_URL ?? DEFAULT_GATEWAY_URL).replace(
    /\/$/,
    "",
  );
  const cleanPath = pathWithQuery.replace(/^\/+/, "");
  const targetUrl = `${base}/readiness/${cleanPath}`;
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
  };
  if (method === "POST") {
    headers["Content-Type"] = "application/json";
  }

  const fetchFn = options.fetchImpl ?? fetch;
  try {
    const upstream = await fetchFn(targetUrl, {
      method,
      headers,
      body: method === "POST" ? rawBody : undefined,
      cache: "no-store",
    });
    const outHeaders = new Headers({ "Cache-Control": "private, no-store" });
    const ct = upstream.headers.get("content-type");
    if (ct) outHeaders.set("Content-Type", ct);
    const cd = upstream.headers.get("content-disposition");
    if (cd) outHeaders.set("Content-Disposition", cd);
    const payload = await upstream.arrayBuffer();
    return new Response(payload, { status: upstream.status, headers: outHeaders });
  } catch {
    return Response.json(
      { detail: "Unable to reach the Career Readiness Engine (C03)." },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
}
