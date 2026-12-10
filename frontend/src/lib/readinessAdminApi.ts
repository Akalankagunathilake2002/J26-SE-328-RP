// Authenticated browser client for Admin Readiness Engine operations through Next.js proxies.

import {
  ReadinessApiError,
  readinessApi,
  type AnalysisDetailResponse,
  type AnalysisHistoryQueryParams,
  type AnalysisHistoryResponse,
  type AnalysisReportResponse,
  type CandidateDiscoveryRun,
  type EngineSettingUpdateResponse,
  type EngineSettingsListResponse,
  type IndustryProfileDetailResponse,
  type IndustryProfileItem,
  type IndustryProfileQueryParams,
  type IndustryProfileSyncStatusResponse,
  type IndustryProfileSyncSummary,
  type ReadinessHealthResponse,
  type ScoringConfigSnapshotItem,
} from "@/lib/readinessApi";

export function resolveAdminReadinessUrl(readinessPath: string): string {
  const normalized = readinessPath.startsWith("/readiness")
    ? readinessPath
    : `/readiness${readinessPath.startsWith("/") ? "" : "/"}${readinessPath}`;
  if (typeof window !== "undefined") {
    return `/api${normalized}`;
  }
  const base = (process.env.API_GATEWAY_URL ?? "http://localhost:8080").replace(/\/$/, "");
  return `${base}${normalized}`;
}

async function parseErrorResponse(res: Response, label: string): Promise<ReadinessApiError> {
  let detailMsg = `${label} (HTTP ${res.status})`;
  let errorCode: string | null = null;
  try {
    const body = await res.json();
    if (typeof body?.detail === "string" && body.detail.trim()) {
      detailMsg = body.detail;
    } else if (body?.detail && typeof body.detail === "object") {
      if (typeof body.detail.error_code === "string") errorCode = body.detail.error_code;
      if (typeof body.detail.message === "string" && body.detail.message.trim()) {
        detailMsg = body.detail.message;
      }
    }
  } catch {
    // Ignore non-JSON error responses
  }
  return new ReadinessApiError(detailMsg, { statusCode: res.status, errorCode });
}

async function fetchAdminReadinessJson<T>(path: string, label: string): Promise<T> {
  const url = resolveAdminReadinessUrl(path);
  let res: Response;
  try {
    res = await fetch(url, { credentials: "same-origin", cache: "no-store" });
  } catch (err) {
    throw new ReadinessApiError(
      err instanceof Error
        ? `Unable to reach the Career Readiness Engine (C03): ${err.message}`
        : label,
      { statusCode: 0, errorCode: "NETWORK_ERROR" },
    );
  }

  if (!res.ok) {
    throw await parseErrorResponse(res, label);
  }

  return res.json() as Promise<T>;
}

export function formatReadinessAdminError(err: unknown, fallback: string): {
  title: string;
  message: string;
  statusCode: number | null;
  errorCode: string | null;
  requiresRelogin: boolean;
  isForbidden: boolean;
} {
  if (err instanceof ReadinessApiError) {
    if (err.statusCode === 401) {
      return {
        title: "Authentication Required",
        message: err.message || "Your session has expired. Please sign in again.",
        statusCode: 401,
        errorCode: err.errorCode,
        requiresRelogin: true,
        isForbidden: false,
      };
    }
    if (err.statusCode === 403) {
      return {
        title: "Permission Denied",
        message: err.message || "Administrator privileges are required for this operation.",
        statusCode: 403,
        errorCode: err.errorCode,
        requiresRelogin: false,
        isForbidden: true,
      };
    }
    if (err.statusCode === 0) {
      return {
        title: "Network Connection Error",
        message: err.message,
        statusCode: 0,
        errorCode: err.errorCode,
        requiresRelogin: false,
        isForbidden: false,
      };
    }
    return {
      title: `Career Readiness Engine Error (HTTP ${err.statusCode})`,
      message: err.message,
      statusCode: err.statusCode,
      errorCode: err.errorCode,
      requiresRelogin: false,
      isForbidden: false,
    };
  }

  const raw = err instanceof Error ? err.message : String(err ?? "");
  return {
    title: "Career Readiness Engine Error",
    message: raw || fallback,
    statusCode: null,
    errorCode: null,
    requiresRelogin: raw.includes("(401)"),
    isForbidden: raw.includes("(403)"),
  };
}

export async function fetchAdminReadinessHealth(): Promise<ReadinessHealthResponse> {
  return fetchAdminReadinessJson<ReadinessHealthResponse>(
    "/readiness/health",
    "Failed to check Career Readiness Engine status",
  );
}

export async function fetchAdminIndustryProfiles(
  params?: IndustryProfileQueryParams,
): Promise<IndustryProfileItem[]> {
  const query = new URLSearchParams();
  if (params?.domain_id) query.set("domain_id", params.domain_id);
  if (params?.career_level) query.set("career_level", params.career_level);
  if (params?.profile_type) query.set("profile_type", params.profile_type);
  if (params?.status) query.set("status", params.status);
  if (params?.latest_only !== undefined) query.set("latest_only", String(params.latest_only));

  const qs = query.toString();
  return fetchAdminReadinessJson<IndustryProfileItem[]>(
    `/readiness/industry-profiles${qs ? `?${qs}` : ""}`,
    "Failed to load assessment profiles",
  );
}

export async function fetchAdminIndustryProfileById(
  industryProfileId: string,
): Promise<IndustryProfileDetailResponse> {
  return fetchAdminReadinessJson<IndustryProfileDetailResponse>(
    `/readiness/industry-profiles/${encodeURIComponent(industryProfileId.trim())}`,
    "Failed to load profile details",
  );
}

export async function fetchAdminReadinessSyncStatus(): Promise<IndustryProfileSyncStatusResponse> {
  return fetchAdminReadinessJson<IndustryProfileSyncStatusResponse>(
    "/readiness/industry-profiles/sync/status",
    "Failed to load synchronisation status",
  );
}

export async function fetchAdminReadinessSettings(): Promise<EngineSettingsListResponse> {
  const url = typeof window !== "undefined" ? "/api/readiness/settings" : resolveAdminReadinessUrl("/readiness/settings");
  let res: Response;
  try {
    res = await fetch(url, { credentials: "same-origin", cache: "no-store" });
  } catch (err) {
    throw new ReadinessApiError(
      err instanceof Error ? `Unable to reach Readiness configuration: ${err.message}` : "Failed to load settings",
      { statusCode: 0, errorCode: "NETWORK_ERROR" },
    );
  }
  if (!res.ok) {
    throw await parseErrorResponse(res, "Failed to load Readiness Engine settings");
  }
  return res.json() as Promise<EngineSettingsListResponse>;
}

export async function updateAdminReadinessSetting(
  settingKey: string,
  value: string | number | boolean,
): Promise<EngineSettingUpdateResponse> {
  const url =
    typeof window !== "undefined"
      ? `/api/readiness/settings/${encodeURIComponent(settingKey.trim())}`
      : resolveAdminReadinessUrl(`/readiness/settings/${encodeURIComponent(settingKey.trim())}`);
  let res: Response;
  try {
    res = await fetch(url, {
      method: "PUT",
      credentials: "same-origin",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ value }),
    });
  } catch (err) {
    throw new ReadinessApiError(
      err instanceof Error ? `Unable to reach Readiness configuration: ${err.message}` : "Failed to save setting",
      { statusCode: 0, errorCode: "NETWORK_ERROR" },
    );
  }
  if (!res.ok) {
    throw await parseErrorResponse(res, "Failed to update Readiness Engine setting");
  }
  return res.json() as Promise<EngineSettingUpdateResponse>;
}

/**
 * Fetches the immutable configuration snapshot used by an analysis version.
 * Returns null if no snapshot exists for that version so historical callers never substitute live defaults.
 */
export async function fetchAdminReadinessConfigSnapshot(
  configVersion: string,
): Promise<ScoringConfigSnapshotItem | null> {
  const cleanVersion = encodeURIComponent(configVersion.trim());
  const url =
    typeof window !== "undefined"
      ? `/api/readiness/settings/snapshots/${cleanVersion}`
      : resolveAdminReadinessUrl(`/readiness/settings/snapshots/${cleanVersion}`);
  let res: Response;
  try {
    res = await fetch(url, { credentials: "same-origin", cache: "no-store" });
  } catch (err) {
    throw new ReadinessApiError(
      err instanceof Error ? `Unable to reach Readiness configuration: ${err.message}` : "Failed to load snapshot",
      { statusCode: 0, errorCode: "NETWORK_ERROR" },
    );
  }
  if (res.status === 404) {
    return null;
  }
  if (!res.ok) {
    throw await parseErrorResponse(res, "Failed to load historical configuration snapshot");
  }
  return res.json() as Promise<ScoringConfigSnapshotItem>;
}

export async function fetchAdminAnalyses(
  params?: AnalysisHistoryQueryParams,
): Promise<AnalysisHistoryResponse> {
  const query = new URLSearchParams();
  if (params?.user_id) query.set("user_id", params.user_id);
  if (params?.status) query.set("status", params.status);
  if (params?.role_id) query.set("role_id", params.role_id);
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  if (params?.offset !== undefined) query.set("offset", String(params.offset));

  const qs = query.toString();
  return fetchAdminReadinessJson<AnalysisHistoryResponse>(
    `/readiness/analyses${qs ? `?${qs}` : ""}`,
    "Failed to load readiness analysis history",
  );
}

export async function fetchAdminAnalysisById(
  analysisId: string,
): Promise<AnalysisDetailResponse> {
  return fetchAdminReadinessJson<AnalysisDetailResponse>(
    `/readiness/analyses/${encodeURIComponent(analysisId.trim())}`,
    "Failed to load analysis details",
  );
}

export async function fetchAdminAnalysisReport(
  analysisId: string,
): Promise<AnalysisReportResponse> {
  return fetchAdminReadinessJson<AnalysisReportResponse>(
    `/readiness/analyses/${encodeURIComponent(analysisId.trim())}/report`,
    "Failed to load analysis explanation report",
  );
}

export async function fetchAdminCandidateDiscoveryRuns(
  analysisId: string,
): Promise<CandidateDiscoveryRun[]> {
  return fetchAdminReadinessJson<CandidateDiscoveryRun[]>(
    `/readiness/analyses/${encodeURIComponent(analysisId.trim())}/candidate-discovery`,
    "Failed to load candidate discovery activity",
  );
}

export async function triggerAdminProfileSync(): Promise<IndustryProfileSyncSummary> {
  return readinessApi.syncIndustryProfiles();
}

export interface C01ProfilePublicationResult {
  profile_id: string;
  profile_type: "ROLE" | "VACANCY";
  profile_version: string;
  profile_status: "DRAFT" | "PUBLISHED" | "ARCHIVED";
  previous_status: "DRAFT" | "PUBLISHED" | "ARCHIVED";
  archived_sibling_count: number;
  published_at: string | null;
}

/** Updates upstream C01 publication status for an industry role or vacancy profile version. */
export async function updateAdminIndustryProfilePublication(
  sourceProfileId: string,
  action: "publish" | "unpublish",
): Promise<C01ProfilePublicationResult> {
  const cleanId = encodeURIComponent(sourceProfileId.trim());
  const url =
    typeof window !== "undefined"
      ? `/api/jobs/admin/role-profiles/${cleanId}/${action}`
      : `${(process.env.API_GATEWAY_URL ?? "http://localhost:8080").replace(/\/$/, "")}/jobs/admin/role-profiles/${cleanId}/${action}`;

  let res: Response;
  try {
    res = await fetch(url, {
      method: "POST",
      credentials: "same-origin",
      cache: "no-store",
    });
  } catch (err) {
    throw new ReadinessApiError(
      err instanceof Error
        ? `Unable to reach Job Market Intelligence (C01): ${err.message}`
        : "Failed to update profile publication status.",
      { statusCode: 0, errorCode: "NETWORK_ERROR" },
    );
  }

  if (!res.ok) {
    throw await parseErrorResponse(res, "Failed to update profile publication status");
  }
  return res.json() as Promise<C01ProfilePublicationResult>;
}
