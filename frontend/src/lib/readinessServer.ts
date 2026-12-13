import "server-only";

import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import type {
  AnalysisDetailResponse,
  AnalysisHistoryQueryParams,
  AnalysisHistoryResponse,
  AnalysisReportResponse,
  CandidateDiscoveryRun,
  EngineSettingsListResponse,
  IndustryProfileDetailResponse,
  IndustryProfileItem,
  IndustryProfileQueryParams,
  IndustryProfileSyncStatusResponse,
  ReadinessHealthResponse,
  ScoringConfigSnapshotItem,
} from "@/lib/readinessApi";

const API_GATEWAY_URL = (process.env.API_GATEWAY_URL ?? "http://localhost:8080").replace(/\/$/, "");

async function readinessServerGet<T>(readinessPath: string, friendlyLabel: string): Promise<T> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) {
    throw new Error(`${friendlyLabel} failed (401): missing session token.`);
  }

  const res = await fetch(`${API_GATEWAY_URL}${readinessPath}`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });

  if (!res.ok) {
    let detail = "";
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") {
        detail = `: ${body.detail}`;
      } else if (body?.detail && typeof body.detail === "object" && typeof body.detail.message === "string") {
        detail = `: ${body.detail.message}`;
      }
    } catch {
      // Ignore parse failures on non-JSON error responses
    }
    throw new Error(`${friendlyLabel} failed (HTTP ${res.status})${detail}`);
  }

  return res.json() as Promise<T>;
}

/** Fetches Career Readiness Engine (C03) health status during SSR. */
export async function fetchServerReadinessHealth(): Promise<ReadinessHealthResponse> {
  return readinessServerGet<ReadinessHealthResponse>(
    "/readiness/health",
    "Checking Career Readiness Engine (C03) service status",
  );
}

/** Fetches synchronized C03 industry profiles intersecting live C01 eligibility during SSR. */
export async function fetchServerReadinessIndustryProfiles(
  params?: IndustryProfileQueryParams,
): Promise<IndustryProfileItem[]> {
  const query = new URLSearchParams();
  if (params?.domain_id) query.set("domain_id", params.domain_id);
  if (params?.career_level) query.set("career_level", params.career_level);
  if (params?.profile_type) query.set("profile_type", params.profile_type);
  if (params?.status) query.set("status", params.status);
  if (params?.latest_only !== undefined) query.set("latest_only", String(params.latest_only));

  const qs = query.toString();
  return readinessServerGet<IndustryProfileItem[]>(
    `/readiness/industry-profiles${qs ? `?${qs}` : ""}`,
    "Loading assessment catalogue profiles",
  );
}

/** Fetches one C03 industry snapshot detail record by ID during SSR. */
export async function fetchServerReadinessIndustryProfileById(
  industryProfileId: string,
): Promise<IndustryProfileDetailResponse> {
  const cleanId = encodeURIComponent(industryProfileId.trim());
  return readinessServerGet<IndustryProfileDetailResponse>(
    `/readiness/industry-profiles/${cleanId}`,
    "Loading profile details",
  );
}

/** Fetches persisted last successful synchronisation status during SSR. */
export async function fetchServerReadinessSyncStatus(): Promise<IndustryProfileSyncStatusResponse> {
  return readinessServerGet<IndustryProfileSyncStatusResponse>(
    "/readiness/industry-profiles/sync/status",
    "Loading synchronisation checkpoint",
  );
}

/** Fetches persistent Career Readiness Engine (C03) configuration settings during SSR. */
export async function fetchServerReadinessSettings(): Promise<EngineSettingsListResponse> {
  return readinessServerGet<EngineSettingsListResponse>(
    "/readiness/settings",
    "Loading Career Readiness Engine (C03) configuration",
  );
}

export interface StudentDirectoryEntry {
  id: string;
  full_name: string;
  email: string;
}

/** Best-effort SSR lookup of student names from the auth service; never throws if unavailable. */
export async function fetchServerAdminStudentDirectory(): Promise<
  Record<string, StudentDirectoryEntry>
> {
  try {
    const token = (await cookies()).get(SESSION_COOKIE)?.value;
    if (!token) return {};

    const res = await fetch(`${API_GATEWAY_URL}/auth/admin/users?role=user&limit=100&offset=0`, {
      headers: { Authorization: `Bearer ${token}` },
      cache: "no-store",
    });
    if (!res.ok) return {};
    const body = (await res.json()) as {
      users?: Array<{ id?: string; full_name?: string; email?: string }>;
    };
    const directory: Record<string, StudentDirectoryEntry> = {};
    for (const user of body.users ?? []) {
      if (user.id && user.full_name) {
        directory[user.id] = {
          id: user.id,
          full_name: user.full_name,
          email: user.email ?? "",
        };
      }
    }
    return directory;
  } catch {
    return {};
  }
}

/** Fetches one immutable configuration snapshot version during SSR, returning null if absent. */
export async function fetchServerReadinessConfigSnapshot(
  configVersion: string,
): Promise<ScoringConfigSnapshotItem | null> {
  const cleanVersion = encodeURIComponent(configVersion.trim());
  try {
    return await readinessServerGet<ScoringConfigSnapshotItem>(
      `/readiness/settings/snapshots/${cleanVersion}`,
      "Loading scoring configuration snapshot",
    );
  } catch (err) {
    if (err instanceof Error && err.message.includes("(HTTP 404)")) {
      return null;
    }
    throw err;
  }
}

/** Fetches paginated C03 analysis history records during SSR. */
export async function fetchServerReadinessAnalyses(
  params?: AnalysisHistoryQueryParams,
): Promise<AnalysisHistoryResponse> {
  const query = new URLSearchParams();
  if (params?.user_id) query.set("user_id", params.user_id);
  if (params?.status) query.set("status", params.status);
  if (params?.role_id) query.set("role_id", params.role_id);
  if (params?.limit !== undefined) query.set("limit", String(params.limit));
  if (params?.offset !== undefined) query.set("offset", String(params.offset));

  const qs = query.toString();
  return readinessServerGet<AnalysisHistoryResponse>(
    `/readiness/analyses${qs ? `?${qs}` : ""}`,
    "Loading readiness analysis history",
  );
}

/** Fetches one detailed readiness analysis execution record during SSR. */
export async function fetchServerReadinessAnalysisById(
  analysisId: string,
): Promise<AnalysisDetailResponse> {
  const cleanId = encodeURIComponent(analysisId.trim());
  return readinessServerGet<AnalysisDetailResponse>(
    `/readiness/analyses/${cleanId}`,
    "Loading analysis details",
  );
}

/** Fetches deterministic explanation report for a completed analysis during SSR. */
export async function fetchServerReadinessAnalysisReport(
  analysisId: string,
): Promise<AnalysisReportResponse> {
  const cleanId = encodeURIComponent(analysisId.trim());
  return readinessServerGet<AnalysisReportResponse>(
    `/readiness/analyses/${cleanId}/report`,
    "Loading analysis explanation report",
  );
}

import type {
  DiscoveryDiagnosticsResponse,
  EmbeddingConsumptionDiagnostics,
} from "@/lib/readinessAdminApi";

/** Fetches candidate discovery execution audit runs scoped to one analysis ID during SSR. */
export async function fetchServerCandidateDiscoveryRuns(
  analysisId: string,
): Promise<CandidateDiscoveryRun[]> {
  const cleanId = encodeURIComponent(analysisId.trim());
  return readinessServerGet<CandidateDiscoveryRun[]>(
    `/readiness/analyses/${cleanId}/candidate-discovery`,
    "Loading candidate discovery activity",
  );
}

/** Fetches C03 embedding consumption health diagnostics during SSR. */
export async function fetchServerEmbeddingConsumptionDiagnostics(params?: {
  scope?: "all" | "profiles";
  limit?: number;
  offset?: number;
}): Promise<EmbeddingConsumptionDiagnostics> {
  const search = new URLSearchParams();
  if (params?.scope) search.set("scope", params.scope);
  if (params?.limit !== undefined) search.set("limit", String(params.limit));
  if (params?.offset !== undefined) search.set("offset", String(params.offset));
  const qs = search.toString();
  return readinessServerGet<EmbeddingConsumptionDiagnostics>(
    `/readiness/diagnostics/embeddings${qs ? `?${qs}` : ""}`,
    "Loading C03 embedding consumption diagnostics",
  );
}

/** Fetches aggregated and paginated C03 candidate discovery diagnostics during SSR. */
export async function fetchServerDiscoveryDiagnostics(params?: {
  status?: string;
  limit?: number;
  offset?: number;
}): Promise<DiscoveryDiagnosticsResponse> {
  const search = new URLSearchParams();
  if (params?.status) search.set("status", params.status);
  if (params?.limit !== undefined) search.set("limit", String(params.limit));
  if (params?.offset !== undefined) search.set("offset", String(params.offset));
  const qs = search.toString();
  return readinessServerGet<DiscoveryDiagnosticsResponse>(
    `/readiness/diagnostics/discovery${qs ? `?${qs}` : ""}`,
    "Loading C03 candidate discovery diagnostics",
  );
}
