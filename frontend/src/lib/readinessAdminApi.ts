// Authenticated browser client for Admin Readiness Engine inspection through Next.js proxies.

import {
  ReadinessApiError,
  readinessApi,
  type AnalysisDetailResponse,
  type AnalysisHistoryQueryParams,
  type AnalysisHistoryResponse,
  type AnalysisReportResponse,
  type CandidateDiscoveryRun,
  type IndustryProfileItem,
  type IndustryProfileQueryParams,
  type IndustryProfileSyncSummary,
  type ReadinessHealthResponse,
} from "@/lib/readinessApi";

/** Read-only description of active C03 scoring and discovery invariants matching backend source. */
export const ACTIVE_SCORING_CONFIGURATION = {
  formulaVersion: "1.0",
  defaultMatchingMethod: "RELATIONSHIP_AWARE",
  baselineComparisonMethod: "EXACT_BASELINE",
  formulaSummary:
    "Overall Readiness (%) = 100 × (Σ demand_weight × readiness_satisfaction) / (Σ demand_weight) across assessable requirements only.",
  pathARule:
    "When both required and student proficiencies exist: proficiency_alignment = min(1.0, student_proficiency / required_proficiency); capability_coverage = coverage_credit × proficiency_alignment.",
  pathBRule:
    "When either required or student proficiency is NULL: proficiency_alignment remains NULL (never fabricated) and capability_coverage = coverage_credit.",
  evidenceConfidenceRule:
    "readiness_satisfaction = capability_coverage × (evidence_confidence ?? 0.0). Missing confidence applies a conservative 0.00 factor without inventing scores.",
  relationshipCreditPolicy: [
    { label: "Exact Canonical or Verified Alias Match", credit: "1.00" },
    { label: "EQUIVALENT_TO (Verified SSKS)", credit: "1.00" },
    { label: "NARROWER_THAN (Student is Source)", credit: "0.75" },
    { label: "BROADER_THAN (Student is Target)", credit: "0.75" },
    { label: "PART_OF (Student is Target)", credit: "0.75" },
    { label: "PART_OF (Student is Source)", credit: "0.50" },
    { label: "RELATED_TO / PREREQUISITE_OF / NO_RELATION / INSUFFICIENT_EVIDENCE", credit: "0.00 (excluded)" },
  ],
  invariants: [
    "Unmapped industry requirements remain UNASSESSED and are excluded from the weighted denominator.",
    "Education and experience requirements are evaluated in separate tables and never contribute to skill readiness percentage.",
    "Candidate relationship discovery runs asynchronously with embeddings purely to propose SSKS review candidates and never alters deterministic scoring or grants readiness credit.",
  ],
} as const;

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

async function fetchAdminReadinessJson<T>(path: string, label: string): Promise<T> {
  const url = resolveAdminReadinessUrl(path);
  let res: Response;
  try {
    res = await fetch(url, { credentials: "same-origin", cache: "no-store" });
  } catch (err) {
    throw new ReadinessApiError(
      err instanceof Error ? `Network error contacting Readiness Engine: ${err.message}` : label,
      { statusCode: 0, errorCode: "NETWORK_ERROR" },
    );
  }

  if (!res.ok) {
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
    throw new ReadinessApiError(detailMsg, { statusCode: res.status, errorCode });
  }

  return res.json() as Promise<T>;
}

export function formatReadinessAdminError(err: unknown, fallback: string): {
  title: string;
  message: string;
  requiresRelogin: boolean;
  isForbidden: boolean;
} {
  if (err instanceof ReadinessApiError) {
    if (err.statusCode === 401) {
      return {
        title: "Authentication Required",
        message: err.message || "Your session has expired. Please sign in again.",
        requiresRelogin: true,
        isForbidden: false,
      };
    }
    if (err.statusCode === 403) {
      return {
        title: "Permission Denied",
        message: err.message || "Admin privileges are required for this operation.",
        requiresRelogin: false,
        isForbidden: true,
      };
    }
    if (err.statusCode === 0) {
      return {
        title: "Network Connection Error",
        message: err.message,
        requiresRelogin: false,
        isForbidden: false,
      };
    }
    return {
      title: `Readiness Engine Error (HTTP ${err.statusCode})`,
      message: err.message,
      requiresRelogin: false,
      isForbidden: false,
    };
  }

  const raw = err instanceof Error ? err.message : String(err ?? "");
  return {
    title: "Readiness Engine Error",
    message: raw || fallback,
    requiresRelogin: raw.includes("(401)"),
    isForbidden: raw.includes("(403)"),
  };
}

export async function fetchAdminReadinessHealth(): Promise<ReadinessHealthResponse> {
  return fetchAdminReadinessJson<ReadinessHealthResponse>(
    "/readiness/health",
    "Failed to check Readiness Engine health",
  );
}

export async function fetchAdminIndustryProfiles(
  params?: IndustryProfileQueryParams,
): Promise<IndustryProfileItem[]> {
  const query = new URLSearchParams();
  if (params?.domain_id) query.set("domain_id", params.domain_id);
  if (params?.career_level) query.set("career_level", params.career_level);
  if (params?.status) query.set("status", params.status);
  if (params?.latest_only !== undefined) query.set("latest_only", String(params.latest_only));

  const qs = query.toString();
  return fetchAdminReadinessJson<IndustryProfileItem[]>(
    `/readiness/industry-profiles${qs ? `?${qs}` : ""}`,
    "Failed to load C03 industry role profiles",
  );
}

export async function fetchAdminIndustryProfileById(
  industryProfileId: string,
): Promise<IndustryProfileItem> {
  return fetchAdminReadinessJson<IndustryProfileItem>(
    `/readiness/industry-profiles/${encodeURIComponent(industryProfileId.trim())}`,
    `Failed to load industry profile ${industryProfileId}`,
  );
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
    `Failed to load analysis ${analysisId}`,
  );
}

export async function fetchAdminAnalysisReport(
  analysisId: string,
): Promise<AnalysisReportResponse> {
  return fetchAdminReadinessJson<AnalysisReportResponse>(
    `/readiness/analyses/${encodeURIComponent(analysisId.trim())}/report`,
    `Failed to load report for analysis ${analysisId}`,
  );
}

export async function fetchAdminCandidateDiscoveryRuns(
  analysisId: string,
): Promise<CandidateDiscoveryRun[]> {
  return fetchAdminReadinessJson<CandidateDiscoveryRun[]>(
    `/readiness/analyses/${encodeURIComponent(analysisId.trim())}/candidate-discovery`,
    `Failed to load candidate discovery runs for ${analysisId}`,
  );
}

export async function triggerAdminProfileSync(): Promise<IndustryProfileSyncSummary> {
  return readinessApi.syncIndustryProfiles();
}
