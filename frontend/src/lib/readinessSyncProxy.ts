// Server-side request forwarding helper for Next.js -> API Gateway manual Readiness sync.

export interface ReadinessSyncProxyOptions {
  token: string | null | undefined;
  gatewayUrl?: string;
  fetchImpl?: typeof fetch;
}

const DEFAULT_GATEWAY_URL = "http://localhost:8080";

/** Forwards an explicit admin sync POST to the Career Readiness Engine using the httpOnly session JWT. */
export async function forwardReadinessSyncRequest(
  options: ReadinessSyncProxyOptions,
): Promise<Response> {
  const token = options.token?.trim();
  if (!token) {
    return Response.json(
      {
        detail: {
          error_code: "SESSION_EXPIRED",
          message: "Your session has ended. Please sign in again.",
        },
      },
      { status: 401, headers: { "Cache-Control": "no-store" } },
    );
  }

  const base = (
    options.gatewayUrl ??
    process.env.API_GATEWAY_URL ??
    DEFAULT_GATEWAY_URL
  ).replace(/\/$/, "");
  const targetUrl = `${base}/readiness/industry-profiles/sync`;
  const fetchFn = options.fetchImpl ?? fetch;

  try {
    const upstream = await fetchFn(targetUrl, {
      method: "POST",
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
      {
        detail: {
          error_code: "SYNC_GATEWAY_UNREACHABLE",
          message: "Unable to reach the Career Readiness Engine synchronisation service.",
        },
      },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
}
