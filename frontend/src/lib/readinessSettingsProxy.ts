// Server-side request forwarding helper for authenticated Readiness Engine persistent settings routes.

export interface ReadinessSettingsProxyOptions {
  token: string | null | undefined;
  gatewayUrl?: string;
  fetchImpl?: typeof fetch;
}

const DEFAULT_GATEWAY_URL = "http://localhost:8080";
const VALID_SETTING_KEY_RE = /^[A-Z][A-Z0-9_]*$/;
const VALID_SNAPSHOT_VERSION_RE = /^[A-Za-z0-9._-]+$/;

export async function forwardReadinessSettingsGet(
  options: ReadinessSettingsProxyOptions,
): Promise<Response> {
  const token = options.token?.trim();
  if (!token) {
    return Response.json(
      { detail: "Your session has ended. Please sign in again." },
      { status: 401, headers: { "Cache-Control": "no-store" } },
    );
  }

  const base = (
    options.gatewayUrl ??
    process.env.API_GATEWAY_URL ??
    DEFAULT_GATEWAY_URL
  ).replace(/\/$/, "");
  const fetchFn = options.fetchImpl ?? fetch;

  try {
    const upstream = await fetchFn(`${base}/readiness/settings`, {
      method: "GET",
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    const outHeaders = new Headers({ "Cache-Control": "private, no-store" });
    const contentType = upstream.headers.get("content-type");
    if (contentType) outHeaders.set("Content-Type", contentType);
    return new Response(await upstream.arrayBuffer(), {
      status: upstream.status,
      headers: outHeaders,
    });
  } catch {
    return Response.json(
      { detail: "Unable to reach the Career Readiness Engine configuration service." },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
}

export async function forwardReadinessSettingUpdate(
  request: Request,
  settingKey: string,
  options: ReadinessSettingsProxyOptions,
): Promise<Response> {
  const token = options.token?.trim();
  if (!token) {
    return Response.json(
      { detail: "Your session has ended. Please sign in again." },
      { status: 401, headers: { "Cache-Control": "no-store" } },
    );
  }

  const cleanKey = settingKey.trim().toUpperCase();
  if (!VALID_SETTING_KEY_RE.test(cleanKey)) {
    return Response.json(
      { detail: "Invalid configuration setting identifier." },
      { status: 400, headers: { "Cache-Control": "no-store" } },
    );
  }

  const base = (
    options.gatewayUrl ??
    process.env.API_GATEWAY_URL ??
    DEFAULT_GATEWAY_URL
  ).replace(/\/$/, "");
  const fetchFn = options.fetchImpl ?? fetch;

  let bodyText: string;
  try {
    bodyText = await request.text();
  } catch {
    return Response.json(
      { detail: "Invalid configuration update payload." },
      { status: 400, headers: { "Cache-Control": "no-store" } },
    );
  }

  try {
    const upstream = await fetchFn(
      `${base}/readiness/settings/${encodeURIComponent(cleanKey)}`,
      {
        method: "PUT",
        headers: {
          Authorization: `Bearer ${token}`,
          "Content-Type": "application/json",
        },
        body: bodyText,
        cache: "no-store",
      },
    );
    const outHeaders = new Headers({ "Cache-Control": "private, no-store" });
    const contentType = upstream.headers.get("content-type");
    if (contentType) outHeaders.set("Content-Type", contentType);
    return new Response(await upstream.arrayBuffer(), {
      status: upstream.status,
      headers: outHeaders,
    });
  } catch {
    return Response.json(
      { detail: "Unable to reach the Career Readiness Engine configuration service." },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
}

export async function forwardReadinessSettingSnapshotGet(
  configVersion: string,
  options: ReadinessSettingsProxyOptions,
): Promise<Response> {
  const token = options.token?.trim();
  if (!token) {
    return Response.json(
      { detail: "Your session has ended. Please sign in again." },
      { status: 401, headers: { "Cache-Control": "no-store" } },
    );
  }

  const cleanVersion = configVersion.trim();
  if (!cleanVersion || cleanVersion === "." || cleanVersion === ".." || !VALID_SNAPSHOT_VERSION_RE.test(cleanVersion)) {
    return Response.json(
      { detail: "Invalid configuration version identifier." },
      { status: 400, headers: { "Cache-Control": "no-store" } },
    );
  }

  const base = (
    options.gatewayUrl ??
    process.env.API_GATEWAY_URL ??
    DEFAULT_GATEWAY_URL
  ).replace(/\/$/, "");
  const fetchFn = options.fetchImpl ?? fetch;

  try {
    const upstream = await fetchFn(
      `${base}/readiness/settings/snapshots/${encodeURIComponent(cleanVersion)}`,
      {
        method: "GET",
        headers: { Authorization: `Bearer ${token}` },
        cache: "no-store",
      },
    );
    const outHeaders = new Headers({ "Cache-Control": "private, no-store" });
    const contentType = upstream.headers.get("content-type");
    if (contentType) outHeaders.set("Content-Type", contentType);
    return new Response(await upstream.arrayBuffer(), {
      status: upstream.status,
      headers: outHeaders,
    });
  } catch {
    return Response.json(
      { detail: "Unable to reach the Career Readiness Engine configuration service." },
      { status: 502, headers: { "Cache-Control": "no-store" } },
    );
  }
}
