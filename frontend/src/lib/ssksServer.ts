import "server-only";

import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import type {
  CandidateEntityItem,
  CandidateEntityListParams,
  CandidateRelationshipItem,
  DomainItem,
  KnowledgeSourceItem,
  SkillItem,
} from "@/lib/ssksApi";

const API_GATEWAY_URL = (process.env.API_GATEWAY_URL ?? "http://localhost:8080").replace(/\/$/, "");

async function ssksServerGet<T>(ssksPath: string): Promise<T | null> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return null;

  const res = await fetch(`${API_GATEWAY_URL}${ssksPath}`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  if (!res.ok) {
    throw new Error(`SSKS SSR request failed (${res.status}) for ${ssksPath}`);
  }
  return res.json() as Promise<T>;
}

/** Fetches candidate entity proposals during SSR using the admin session cookie. */
export async function fetchServerSsksCandidateEntities(
  params?: CandidateEntityListParams,
): Promise<CandidateEntityItem[]> {
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  if (params?.entity_type) searchParams.set("entity_type", params.entity_type);
  if (params?.review_status) searchParams.set("review_status", params.review_status);
  if (params?.resolution_outcome) searchParams.set("resolution_outcome", params.resolution_outcome);
  if (params?.source_component) searchParams.set("source_component", params.source_component);
  if (params?.search) searchParams.set("search", params.search);
  if (params?.reviewed_after) searchParams.set("reviewed_after", params.reviewed_after);

  const query = searchParams.toString();
  const data = await ssksServerGet<CandidateEntityItem[]>(
    `/ssks/candidates/entities${query ? `?${query}` : ""}`,
  );
  return data ?? [];
}

/** Fetches active SSKS domains during SSR. */
export async function fetchServerSsksDomains(status?: string): Promise<DomainItem[]> {
  const query = status ? `?status=${encodeURIComponent(status)}` : "";
  const data = await ssksServerGet<DomainItem[]>(`/ssks/domains/${query}`);
  return data ?? [];
}

/** Fetches registered knowledge sources during SSR for explicit alias/external ID attribution. */
export async function fetchServerSsksSources(): Promise<KnowledgeSourceItem[]> {
  const data = await ssksServerGet<KnowledgeSourceItem[]>("/ssks/sources?limit=100");
  return data ?? [];
}

/** Fetches candidate relationships during SSR using the session JWT. */
export async function fetchServerSsksCandidateRelationships(params?: {
  limit?: number;
  review_status?: string;
}): Promise<CandidateRelationshipItem[]> {
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.review_status) searchParams.set("review_status", params.review_status);
  const query = searchParams.toString();
  const data = await ssksServerGet<CandidateRelationshipItem[]>(
    `/ssks/candidates/relationships${query ? `?${query}` : ""}`,
  );
  return data ?? [];
}

/** Fetches canonical skills list during SSR using the session JWT. */
export async function fetchServerSsksSkillsBatch(limit: number = 500): Promise<SkillItem[]> {
  const data = await ssksServerGet<SkillItem[]>(`/ssks/skills/?limit=${limit}&offset=0`);
  return data ?? [];
}
