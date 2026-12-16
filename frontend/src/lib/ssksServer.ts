import "server-only";

import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import {
  parseXTotalCount,
  type CandidateEntityItem,
  type CandidateEntityListParams,
  type CandidateRelationshipItem,
  type CandidateRelationshipListParams,
  type DomainItem,
  type KnowledgeSourceItem,
  type PaginatedListResult,
  type RoleItem,
  type SkillEmbeddingLifecycleSummary,
  type SkillEmbeddingStatusItem,
  type SkillEmbeddingStatusListParams,
  type SkillItem,
  type SkillRelationshipItem,
  type SsksSystemSettingsListResponse,
} from "@/lib/ssksApi";

const API_GATEWAY_URL = (process.env.API_GATEWAY_URL ?? "http://localhost:8080").replace(/\/$/, "");
const SSKS_PAGE_SIZE = 500;
const MAX_PAGINATION_PAGES = 200;

async function ssksServerGetResponse(ssksPath: string): Promise<Response | null> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return null;

  const res = await fetch(`${API_GATEWAY_URL}${ssksPath}`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  if (!res.ok) {
    let detail = "";
    try {
      const text = await res.text();
      if (text) {
        try {
          const parsed = JSON.parse(text) as { detail?: unknown; message?: unknown };
          if (typeof parsed.detail === "string") {
            detail = parsed.detail;
          } else if (typeof parsed.message === "string") {
            detail = parsed.message;
          }
        } catch {
          const trimmed = text.trim();
          if (trimmed.length > 0 && trimmed.length <= 300) {
            detail = trimmed;
          }
        }
      }
    } catch {
      // Ignore upstream body read errors during SSR error reporting.
    }
    const suffix = detail ? `: ${detail}` : "";
    throw new Error(`SSKS SSR request failed (${res.status}) for ${ssksPath}${suffix}`);
  }
  return res;
}

async function ssksServerGet<T>(ssksPath: string): Promise<T | null> {
  const res = await ssksServerGetResponse(ssksPath);
  if (!res) return null;
  return res.json() as Promise<T>;
}

// Pages through SSKS list endpoints in 500-record batches while deduplicating across page boundaries.
async function fetchServerSsksPaginated<T>(
  buildPath: (limit: number, offset: number) => string,
  getId: (item: T) => string,
): Promise<T[]> {
  const items: T[] = [];
  const seenIds = new Set<string>();
  let offset = 0;

  for (let page = 0; page < MAX_PAGINATION_PAGES; page++) {
    const path = buildPath(SSKS_PAGE_SIZE, offset);
    const batch = await ssksServerGet<T[]>(path);
    if (batch === null) {
      throw new Error(`SSKS SSR request failed (401): missing session token for ${path}`);
    }
    if (!Array.isArray(batch)) {
      throw new Error(`SSKS SSR returned an unexpected payload for ${path}`);
    }
    for (const item of batch) {
      const id = getId(item);
      if (!seenIds.has(id)) {
        seenIds.add(id);
        items.push(item);
      }
    }
    if (batch.length < SSKS_PAGE_SIZE) {
      return items;
    }
    offset += SSKS_PAGE_SIZE;
  }

  throw new Error("SSKS SSR pagination exceeded maximum page limit");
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
  const path = `/ssks/domains/${query}`;
  const data = await ssksServerGet<DomainItem[]>(path);
  if (data === null) {
    throw new Error(`SSKS SSR request failed (401): missing session token for ${path}`);
  }
  return data;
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

// Fetches all canonical roles during SSR by paginating in 500-record batches.
export async function fetchServerSsksRolesAll(): Promise<RoleItem[]> {
  return fetchServerSsksPaginated<RoleItem>(
    (limit, offset) => `/ssks/roles/?limit=${limit}&offset=${offset}`,
    (role) => role.role_id,
  );
}

// Fetches all canonical skills during SSR by paginating in 500-record batches.
export async function fetchServerSsksSkillsAll(): Promise<SkillItem[]> {
  return fetchServerSsksPaginated<SkillItem>(
    (limit, offset) => `/ssks/skills/?limit=${limit}&offset=${offset}`,
    (skill) => skill.skill_id,
  );
}

// Fetches all skill relationships during SSR by paginating in 500-record batches.
export async function fetchServerSsksRelationshipsAll(): Promise<SkillRelationshipItem[]> {
  return fetchServerSsksPaginated<SkillRelationshipItem>(
    (limit, offset) => `/ssks/relationships?limit=${limit}&offset=${offset}`,
    (rel) => rel.relationship_id,
  );
}

// Fetches one server-side paginated slice of canonical skills during SSR without loading the full catalogue.
export async function fetchServerSsksSkillsPage(params?: {
  limit?: number;
  offset?: number;
  status?: string;
  skill_type?: string;
  skill_nature?: string;
  domain_id?: string;
  search?: string;
}): Promise<PaginatedListResult<SkillItem>> {
  const pageSize = Math.max(1, Math.min(params?.limit ?? 10, 499));
  const searchParams = new URLSearchParams();
  searchParams.set("limit", String(pageSize + 1));
  searchParams.set("offset", String(Math.max(0, params?.offset ?? 0)));
  if (params?.status) searchParams.set("status", params.status);
  if (params?.skill_type) searchParams.set("skill_type", params.skill_type);
  if (params?.skill_nature) searchParams.set("skill_nature", params.skill_nature);
  if (params?.domain_id) searchParams.set("domain_id", params.domain_id);
  if (params?.search && params.search.trim()) searchParams.set("search", params.search.trim());

  const path = `/ssks/skills/?${searchParams.toString()}`;
  const res = await ssksServerGetResponse(path);
  if (!res) {
    throw new Error(`SSKS SSR request failed (401): missing session token for ${path}`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as SkillItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
}

// Fetches one server-side paginated slice of canonical roles during SSR without loading the full catalogue.
export async function fetchServerSsksRolesPage(params?: {
  limit?: number;
  offset?: number;
  status?: string;
  domain_id?: string;
  search?: string;
}): Promise<PaginatedListResult<RoleItem>> {
  const pageSize = Math.max(1, Math.min(params?.limit ?? 10, 499));
  const searchParams = new URLSearchParams();
  searchParams.set("limit", String(pageSize + 1));
  searchParams.set("offset", String(Math.max(0, params?.offset ?? 0)));
  if (params?.status) searchParams.set("status", params.status);
  if (params?.domain_id) searchParams.set("domain_id", params.domain_id);
  if (params?.search && params.search.trim()) searchParams.set("search", params.search.trim());

  const path = `/ssks/roles/?${searchParams.toString()}`;
  const res = await ssksServerGetResponse(path);
  if (!res) {
    throw new Error(`SSKS SSR request failed (401): missing session token for ${path}`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as RoleItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
}

// Fetches one server-side paginated slice of canonical relationships during SSR without loading the full graph.
export async function fetchServerSsksRelationshipsPage(params?: {
  limit?: number;
  offset?: number;
  source_skill_id?: string;
  target_skill_id?: string;
  relationship_type?: string;
  verification_status?: string;
  search?: string;
}): Promise<PaginatedListResult<SkillRelationshipItem>> {
  const pageSize = Math.max(1, Math.min(params?.limit ?? 10, 499));
  const searchParams = new URLSearchParams();
  searchParams.set("limit", String(pageSize + 1));
  searchParams.set("offset", String(Math.max(0, params?.offset ?? 0)));
  if (params?.source_skill_id) searchParams.set("source_skill_id", params.source_skill_id);
  if (params?.target_skill_id) searchParams.set("target_skill_id", params.target_skill_id);
  if (params?.relationship_type) searchParams.set("relationship_type", params.relationship_type);
  if (params?.verification_status) searchParams.set("verification_status", params.verification_status);
  if (params?.search && params.search.trim()) searchParams.set("search", params.search.trim());

  const path = `/ssks/relationships?${searchParams.toString()}`;
  const res = await ssksServerGetResponse(path);
  if (!res) {
    throw new Error(`SSKS SSR request failed (401): missing session token for ${path}`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as SkillRelationshipItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
}

// Fetches one server-side paginated slice of candidate entities during SSR without loading the full queue.
export async function fetchServerSsksCandidateEntitiesPage(
  params?: CandidateEntityListParams,
): Promise<PaginatedListResult<CandidateEntityItem>> {
  const pageSize = Math.max(1, Math.min(params?.limit ?? 10, 499));
  const searchParams = new URLSearchParams();
  searchParams.set("limit", String(pageSize + 1));
  searchParams.set("offset", String(Math.max(0, params?.offset ?? 0)));
  if (params?.entity_type) searchParams.set("entity_type", params.entity_type);
  if (params?.review_status) searchParams.set("review_status", params.review_status);
  if (params?.resolution_outcome) searchParams.set("resolution_outcome", params.resolution_outcome);
  if (params?.source_component && params.source_component.trim()) {
    searchParams.set("source_component", params.source_component.trim());
  }
  if (params?.search && params.search.trim()) searchParams.set("search", params.search.trim());
  if (params?.reviewed_after && params.reviewed_after.trim()) {
    searchParams.set("reviewed_after", params.reviewed_after.trim());
  }

  const path = `/ssks/candidates/entities?${searchParams.toString()}`;
  const res = await ssksServerGetResponse(path);
  if (!res) {
    throw new Error(`SSKS SSR request failed (401): missing session token for ${path}`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as CandidateEntityItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
}

// Fetches one server-side paginated slice of candidate relationships during SSR without loading the full queue.
export async function fetchServerSsksCandidateRelationshipsPage(
  params?: CandidateRelationshipListParams,
): Promise<PaginatedListResult<CandidateRelationshipItem>> {
  const pageSize = Math.max(1, Math.min(params?.limit ?? 10, 499));
  const searchParams = new URLSearchParams();
  searchParams.set("limit", String(pageSize + 1));
  searchParams.set("offset", String(Math.max(0, params?.offset ?? 0)));
  if (params?.source_skill_id) searchParams.set("source_skill_id", params.source_skill_id);
  if (params?.target_skill_id) searchParams.set("target_skill_id", params.target_skill_id);
  if (params?.relationship_type) searchParams.set("relationship_type", params.relationship_type);
  if (params?.review_status) searchParams.set("review_status", params.review_status);

  const path = `/ssks/candidates/relationships?${searchParams.toString()}`;
  const res = await ssksServerGetResponse(path);
  if (!res) {
    throw new Error(`SSKS SSR request failed (401): missing session token for ${path}`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as CandidateRelationshipItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
}

// Fetches a single canonical skill during SSR for targeted relationship label resolution.
export async function fetchServerSsksSkillById(skillId: string): Promise<SkillItem | null> {
  const cleanId = encodeURIComponent(skillId.trim());
  return ssksServerGet<SkillItem>(`/ssks/skills/${cleanId}`);
}

export async function fetchServerSsksEmbeddingSummary(): Promise<SkillEmbeddingLifecycleSummary | null> {
  return ssksServerGet<SkillEmbeddingLifecycleSummary>("/ssks/embeddings/skills/summary");
}

export async function fetchServerSsksEmbeddingStatusesPage(
  params?: SkillEmbeddingStatusListParams,
): Promise<PaginatedListResult<SkillEmbeddingStatusItem>> {
  const pageSize = Math.max(1, Math.min(params?.limit ?? 10, 499));
  const searchParams = new URLSearchParams();
  searchParams.set("limit", String(pageSize + 1));
  searchParams.set("offset", String(Math.max(0, params?.offset ?? 0)));
  if (params?.sync_status) searchParams.set("sync_status", params.sync_status);
  if (params?.skill_id) searchParams.set("skill_id", params.skill_id);

  const path = `/ssks/embeddings/skills/status?${searchParams.toString()}`;
  const res = await ssksServerGetResponse(path);
  if (!res) {
    throw new Error(`SSKS SSR request failed (401): missing session token for ${path}`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as SkillEmbeddingStatusItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
}

export async function fetchServerSsksSettings(): Promise<SsksSystemSettingsListResponse | null> {
  return ssksServerGet<SsksSystemSettingsListResponse>("/ssks/settings");
}
