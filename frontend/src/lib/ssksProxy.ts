// Server-side request forwarding helper for Next.js -> API Gateway SSKS routes.

export interface SsksProxyOptions {
  token: string | null | undefined;
  gatewayUrl?: string;
  fetchImpl?: typeof fetch;
}

const DEFAULT_GATEWAY_URL = "http://localhost:8080";

/** Builds a safe gateway target URL preserving trailing slashes and query parameters. */
export function buildSsksGatewayUrl(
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
  const trailingSlash = parsed.pathname.endsWith("/") ? "/" : "";
  const encodedPath = pathSegments.map((s) => encodeURIComponent(s)).join("/");
  const base = gatewayUrl.replace(/\/$/, "");
  return `${base}/ssks/${encodedPath}${trailingSlash}${parsed.search}`;
}

/** Forwards an authenticated SSKS API request using the httpOnly session JWT. */
export async function forwardSsksRequest(
  request: Request,
  pathSegments: string[],
  options: SsksProxyOptions,
): Promise<Response> {
  const token = options.token?.trim();
  if (!token) {
    return Response.json(
      { detail: "Your session has ended. Log in again." },
      { status: 401, headers: { "Cache-Control": "no-store" } },
    );
  }

  const targetUrl = buildSsksGatewayUrl(request.url, pathSegments, options.gatewayUrl);
  if (!targetUrl) {
    return Response.json({ detail: "Invalid SSKS resource path." }, { status: 400 });
  }

  const method = request.method.toUpperCase();
  const headers: Record<string, string> = {
    Authorization: `Bearer ${token}`,
  };
  const contentType = request.headers.get("content-type");
  if (contentType) {
    headers["Content-Type"] = contentType;
  }

  let body: string | undefined;
  if (method !== "GET" && method !== "HEAD" && method !== "DELETE") {
    const raw = await request.text();
    if (raw.length > 0) body = raw;
  }

  const fetchFn = options.fetchImpl ?? fetch;
  try {
    let upstream = await fetchFn(targetUrl, {
      method,
      headers,
      body,
      cache: "no-store",
      redirect: "manual",
    });

    // Follow a gateway/upstream redirect onto the configured gateway base URL instead of trusting port-stripped Location hosts.
    if (upstream.status >= 300 && upstream.status < 400) {
      const location = upstream.headers.get("location");
      if (location) {
        const resolved = new URL(location, targetUrl);
        if (resolved.pathname.startsWith("/ssks/")) {
          const gatewayBase = (
            options.gatewayUrl ??
            process.env.API_GATEWAY_URL ??
            DEFAULT_GATEWAY_URL
          ).replace(/\/$/, "");
          upstream = await fetchFn(`${gatewayBase}${resolved.pathname}${resolved.search}`, {
            method,
            headers,
            body,
            cache: "no-store",
            redirect: "manual",
          });
        }
      }
    }
    const outHeaders = new Headers({ "Cache-Control": "private, no-store" });
    const upstreamType = upstream.headers.get("content-type");
    if (upstreamType) outHeaders.set("Content-Type", upstreamType);
    const totalCount = upstream.headers.get("x-total-count");
    if (totalCount) outHeaders.set("X-Total-Count", totalCount);

    if (upstream.status === 204) {
      return new Response(null, { status: 204, headers: outHeaders });
    }
    const payloadText = await upstream.text();
    return new Response(payloadText, { status: upstream.status, headers: outHeaders });
  } catch {
    return Response.json(
      { detail: "SSKS service unavailable through API Gateway." },
      { status: 503, headers: { "Cache-Control": "no-store" } },
    );
  }
}
