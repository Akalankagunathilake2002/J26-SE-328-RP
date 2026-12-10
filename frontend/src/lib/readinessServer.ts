import "server-only";

import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import type {
  AnalysisDetailResponse,
  AnalysisHistoryQueryParams,
  AnalysisHistoryResponse,
  AnalysisReportResponse,
  CandidateDiscoveryRun,
  IndustryProfileItem,
  IndustryProfileQueryParams,
  ReadinessHealthResponse,
} from "@/lib/readinessApi";

const API_GATEWAY_URL = (process.env.API_GATEWAY_URL ?? "http://localhost:8080").replace(/\/$/, "");

async function readinessServerGet<T>(readinessPath: string): Promise<T> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) {
    throw new Error(`Readiness SSR request failed (401): missing session token for ${readinessPath}`);
  }

  const res = await fetch(`${API_GATEWAY_URL}${readinessPath}`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });

  if (!res.ok) {
    let detail = "";
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = `: ${body.detail}`;
    } catch {
      // Ignore parse failures on non-JSON error responses
    }
    throw new Error(`Readiness SSR request failed (${res.status}) for ${readinessPath}${detail}`);
  }

  return res.json() as Promise<T>;
}

/** Fetches C03 readiness-engine health status during SSR. */
export async function fetchServerReadinessHealth(): Promise<ReadinessHealthResponse> {
  return readinessServerGet<ReadinessHealthResponse>("/readiness/health");
}

/** Fetches synchronized C03 industry profiles intersecting live C01 eligibility during SSR. */
export async function fetchServerReadinessIndustryProfiles(
  params?: IndustryProfileQueryParams,
): Promise<IndustryProfileItem[]> {
  const query = new URLSearchParams();
  if (params?.domain_id) query.set("domain_id", params.domain_id);
  if (params?.career_level) query.set("career_level", params.career_level);
  if (params?.status) query.set("status", params.status);
  if (params?.latest_only !== undefined) query.set("latest_only", String(params.latest_only));

  const qs = query.toString();
  return readinessServerGet<IndustryProfileItem[]>(`/readiness/industry-profiles${qs ? `?${qs}` : ""}`);
}

/** Fetches one C03 industry snapshot header by ID during SSR. */
export async function fetchServerReadinessIndustryProfileById(
  industryProfileId: string,
): Promise<IndustryProfileItem> {
  const cleanId = encodeURIComponent(industryProfileId.trim());
  return readinessServerGet<IndustryProfileItem>(`/readiness/industry-profiles/${cleanId}`);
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
  return readinessServerGet<AnalysisHistoryResponse>(`/readiness/analyses${qs ? `?${qs}` : ""}`);
}

/** Fetches one detailed readiness analysis execution record during SSR. */
export async function fetchServerReadinessAnalysisById(
  analysisId: string,
): Promise<AnalysisDetailResponse> {
  const cleanId = encodeURIComponent(analysisId.trim());
  return readinessServerGet<AnalysisDetailResponse>(`/readiness/analyses/${cleanId}`);
}

/** Fetches deterministic explanation report for a completed analysis during SSR. */
export async function fetchServerReadinessAnalysisReport(
  analysisId: string,
): Promise<AnalysisReportResponse> {
  const cleanId = encodeURIComponent(analysisId.trim());
  return readinessServerGet<AnalysisReportResponse>(`/readiness/analyses/${cleanId}/report`);
}

/** Fetches candidate discovery execution audit runs scoped to one analysis ID during SSR. */
export async function fetchServerCandidateDiscoveryRuns(
  analysisId: string,
): Promise<CandidateDiscoveryRun[]> {
  const cleanId = encodeURIComponent(analysisId.trim());
  return readinessServerGet<CandidateDiscoveryRun[]>(
    `/readiness/analyses/${cleanId}/candidate-discovery`,
  );
}
