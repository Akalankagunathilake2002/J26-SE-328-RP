import "server-only";

import { cookies } from "next/headers";

import { SESSION_COOKIE } from "@/lib/auth";
import type {
  CandidateEntityItem,
  CandidateEntityListParams,
  CandidateRelationshipItem,
  DomainItem,
  KnowledgeSourceItem,
  RoleAliasItem,
  RoleExternalIdItem,
  RoleItem,
  SkillAliasItem,
  SkillExternalIdItem,
  SkillItem,
  SkillRelationshipItem,
} from "@/lib/ssksApi";

const API_GATEWAY_URL = (process.env.API_GATEWAY_URL ?? "http://localhost:8080").replace(/\/$/, "");

export class SsksServerHttpError extends Error {
  status: number;
  constructor(status: number, message: string) {
    super(message);
    this.name = "SsksServerHttpError";
    this.status = status;
  }
}

async function ssksServerGet<T>(ssksPath: string): Promise<T | null> {
  const token = (await cookies()).get(SESSION_COOKIE)?.value;
  if (!token) return null;

  const res = await fetch(`${API_GATEWAY_URL}${ssksPath}`, {
    headers: { Authorization: `Bearer ${token}` },
    cache: "no-store",
  });
  if (!res.ok) {
    throw new SsksServerHttpError(res.status, `SSKS SSR request failed (${res.status}) for ${ssksPath}`);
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
  const data = await ssksServerGet<SkillItem[]>(`/ssks/skills?limit=${limit}&offset=0`);
  return data ?? [];
}

async function paginateServerList<T>(
  buildPath: (limit: number, offset: number) => string,
  pageSize: number = 500,
): Promise<T[]> {
  const all: T[] = [];
  let offset = 0;
  while (true) {
    const batch = (await ssksServerGet<T[]>(buildPath(pageSize, offset))) ?? [];
    all.push(...batch);
    if (batch.length < pageSize) break;
    offset += pageSize;
  }
  return all;
}

export async function fetchServerSsksSkillsAll(params?: {
  domain_id?: string;
}): Promise<SkillItem[]> {
  const domainFilter = params?.domain_id
    ? `&domain_id=${encodeURIComponent(params.domain_id)}`
    : "";
  return paginateServerList<SkillItem>(
    (l, o) => `/ssks/skills?limit=${l}&offset=${o}${domainFilter}`,
  );
}

export async function fetchServerSsksRolesAll(params?: {
  domain_id?: string;
}): Promise<RoleItem[]> {
  const domainFilter = params?.domain_id
    ? `&domain_id=${encodeURIComponent(params.domain_id)}`
    : "";
  return paginateServerList<RoleItem>(
    (l, o) => `/ssks/roles?limit=${l}&offset=${o}${domainFilter}`,
  );
}

export async function fetchServerSsksRelationshipsAll(): Promise<SkillRelationshipItem[]> {
  return paginateServerList<SkillRelationshipItem>((l, o) => `/ssks/relationships?limit=${l}&offset=${o}`);
}

export async function fetchServerSsksSkillById(skillId: string): Promise<SkillItem | null> {
  return ssksServerGet<SkillItem>(`/ssks/skills/${encodeURIComponent(skillId)}`);
}

export async function fetchServerSsksSkillDomains(skillId: string): Promise<DomainItem[]> {
  return (await ssksServerGet<DomainItem[]>(`/ssks/skills/${encodeURIComponent(skillId)}/domains`)) ?? [];
}

export async function fetchServerSsksSkillAliases(skillId: string): Promise<SkillAliasItem[]> {
  return (
    (await ssksServerGet<SkillAliasItem[]>(
      `/ssks/skills/${encodeURIComponent(skillId)}/aliases?limit=500`,
    )) ?? []
  );
}

export async function fetchServerSsksSkillExternalIds(skillId: string): Promise<SkillExternalIdItem[]> {
  return (
    (await ssksServerGet<SkillExternalIdItem[]>(
      `/ssks/skills/${encodeURIComponent(skillId)}/external-ids?limit=500`,
    )) ?? []
  );
}

export async function fetchServerSsksSkillRelationships(
  skillId: string,
): Promise<{ outgoing: SkillRelationshipItem[]; incoming: SkillRelationshipItem[] }> {
  const encoded = encodeURIComponent(skillId);
  const [outgoing, incoming] = await Promise.all([
    ssksServerGet<SkillRelationshipItem[]>(`/ssks/relationships?source_skill_id=${encoded}&limit=500`),
    ssksServerGet<SkillRelationshipItem[]>(`/ssks/relationships?target_skill_id=${encoded}&limit=500`),
  ]);
  return { outgoing: outgoing ?? [], incoming: incoming ?? [] };
}

export async function fetchServerSsksRoleById(roleId: string): Promise<RoleItem | null> {
  return ssksServerGet<RoleItem>(`/ssks/roles/${encodeURIComponent(roleId)}`);
}

export async function fetchServerSsksRoleDomains(roleId: string): Promise<DomainItem[]> {
  return (await ssksServerGet<DomainItem[]>(`/ssks/roles/${encodeURIComponent(roleId)}/domains`)) ?? [];
}

export async function fetchServerSsksRoleAliases(roleId: string): Promise<RoleAliasItem[]> {
  return (
    (await ssksServerGet<RoleAliasItem[]>(
      `/ssks/roles/${encodeURIComponent(roleId)}/aliases?limit=500`,
    )) ?? []
  );
}

export async function fetchServerSsksRoleExternalIds(roleId: string): Promise<RoleExternalIdItem[]> {
  return (
    (await ssksServerGet<RoleExternalIdItem[]>(
      `/ssks/roles/${encodeURIComponent(roleId)}/external-ids?limit=500`,
    )) ?? []
  );
}

export async function fetchServerSsksDomainById(domainId: string): Promise<DomainItem | null> {
  return ssksServerGet<DomainItem>(`/ssks/domains/${encodeURIComponent(domainId)}`);
}

export async function fetchServerSsksRelationshipById(
  relationshipId: string,
): Promise<SkillRelationshipItem | null> {
  return ssksServerGet<SkillRelationshipItem>(
    `/ssks/relationships/${encodeURIComponent(relationshipId)}`,
  );
}
