// Server-side request forwarding helper for Next.js -> API Gateway C01 admin lifecycle calls.

export interface JobsProfilePublicationProxyOptions {
  token: string | null | undefined;
  profileId: string;
  action: string;
  gatewayUrl?: string;
  fetchImpl?: typeof fetch;
}

const DEFAULT_GATEWAY_URL = "http://localhost:8080";
const UUID_RE = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

/** Forwards an admin profile publish/unpublish POST to Job Market Intelligence (C01). */
export async function forwardC01ProfilePublicationRequest(
  options: JobsProfilePublicationProxyOptions,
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

  const profileId = options.profileId.trim();
  const action = options.action.trim().toLowerCase();
  if (!UUID_RE.test(profileId) || (action !== "publish" && action !== "unpublish")) {
    return Response.json(
      {
        detail: {
          error_code: "INVALID_PUBLICATION_REQUEST",
          message: "Invalid industry profile identifier or publication action.",
        },
      },
      { status: 400, headers: { "Cache-Control": "no-store" } },
    );
  }

  const base = (
    options.gatewayUrl ??
    process.env.API_GATEWAY_URL ??
    DEFAULT_GATEWAY_URL
  ).replace(/\/$/, "");
  const targetUrl = `${base}/jobs/admin/role-profiles/${encodeURIComponent(profileId)}/${action}`;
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
          error_code: "C01_GATEWAY_UNREACHABLE",
          message:
            "Unable to reach Job Market Intelligence (C01) to update profile publication status.",
        },
      },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
}

