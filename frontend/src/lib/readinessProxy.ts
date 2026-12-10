// Server-side request forwarding helper for authenticated read-only Readiness Engine admin routes.

export interface ReadinessProxyOptions {
  token: string | null | undefined;
  gatewayUrl?: string;
  fetchImpl?: typeof fetch;
}

const DEFAULT_GATEWAY_URL = "http://localhost:8080";

/** Builds a safe Readiness gateway target URL while blocking path traversal. */
export function buildReadinessGatewayUrl(
  requestUrl: string,
  pathSegments: string[],
  gatewayUrl: string = process.env.API_GATEWAY_URL ?? DEFAULT_GATEWAY_URL,
): string | null {
  if (!pathSegments || pathSegments.length === 0) return null;
  for (const segment of pathSegments) {
    if (!segment || segment === "." || segment === ".." || segment.includes("\\")) {
      return null;
    }
  }

  const parsed = new URL(requestUrl);
  const encodedPath = pathSegments.map((s) => encodeURIComponent(s)).join("/");
  const base = gatewayUrl.replace(/\/$/, "");
  return `${base}/readiness/${encodedPath}${parsed.search}`;
}

/** Forwards an authenticated read-only Readiness request using the httpOnly session JWT. */
export async function forwardReadinessRequest(
  request: Request,
  pathSegments: string[],
  options: ReadinessProxyOptions,
): Promise<Response> {
  const method = request.method.toUpperCase();
  if (method !== "GET" && method !== "HEAD") {
    return Response.json(
      { detail: "Only read-only GET requests are permitted through this proxy." },
      { status: 405, headers: { "Cache-Control": "no-store" } },
    );
  }

  const token = options.token?.trim();
  if (!token) {
    return Response.json(
      { detail: "Your session has ended. Log in again." },
      { status: 401, headers: { "Cache-Control": "no-store" } },
    );
  }

  const targetUrl = buildReadinessGatewayUrl(request.url, pathSegments, options.gatewayUrl);
  if (!targetUrl) {
    return Response.json({ detail: "Invalid Readiness resource path." }, { status: 400 });
  }

  const fetchFn = options.fetchImpl ?? fetch;
  try {
    const upstream = await fetchFn(targetUrl, {
      method,
      headers: {
        Authorization: `Bearer ${token}`,
      },
      cache: "no-store",
    });

    const outHeaders = new Headers({ "Cache-Control": "private, no-store" });
    const contentType = upstream.headers.get("content-type");
    if (contentType) {
      outHeaders.set("Content-Type", contentType);
    }
    const payload = await upstream.arrayBuffer();
    return new Response(payload, {
      status: upstream.status,
      headers: outHeaders,
    });
  } catch {
    return Response.json(
      { detail: "Unable to reach the Readiness Engine service." },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
}
