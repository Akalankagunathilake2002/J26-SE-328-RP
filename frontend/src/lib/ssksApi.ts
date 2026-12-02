// API client module for the Shared Skill Knowledge Service (SSKS) microservice

const API_BASE =
  process.env.NEXT_PUBLIC_API_URL ||
  (typeof window === "undefined" ? process.env.API_GATEWAY_URL : undefined) ||
  "http://localhost:8080";

// Browser requests go through same-origin Next.js API proxy so httpOnly JWT cookies are attached server-side.
export function resolveSsksUrl(ssksPath: string): string {
  const normalized = ssksPath.startsWith("/ssks") ? ssksPath : `/ssks${ssksPath}`;
  if (typeof window !== "undefined") {
    return `/api${normalized}`;
  }
  return `${API_BASE.replace(/\/$/, "")}${normalized}`;
}

export interface DomainItem {
  domain_id: string;
  name: string;
  code: string;
  description: string | null;
  status: string;
}

export interface RoleItem {
  role_id: string;
  preferred_name: string;
  description: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export interface SkillItem {
  skill_id: string;
  preferred_name: string;
  description: string | null;
  skill_type: string;
  skill_nature: string | null;
  status: string;
  created_at: string;
  updated_at: string;
}

export type SkillRelationshipType =
  | "EQUIVALENT_TO"
  | "BROADER_THAN"
  | "NARROWER_THAN"
  | "PART_OF"
  | "PREREQUISITE_OF"
  | "RELATED_TO";

export interface SkillRelationshipItem {
  relationship_id: string;
  source_skill_id: string;
  target_skill_id: string;
  relationship_type: SkillRelationshipType;
  verification_status: string;
  source_id: string | null;
  evidence_note: string | null;
  evidence_description?: string | null;
  evidence_url?: string | null;
  reviewed_by?: string | null;
  created_at: string;
  updated_at: string;
}

export type CandidateReviewStatus = "PENDING" | "APPROVED" | "REJECTED";
export type CandidateEntityType = "SKILL" | "ROLE";
export type CandidateResolutionOutcome = "NEW_CANONICAL" | "MAPPED_EXISTING" | "REJECTED";
export type SubmissionMethod = "MANUAL" | "SERVICE" | "LLM_PROPOSAL";

export interface KnowledgeSourceItem {
  source_id: string;
  source_code: string;
  source_name: string;
  source_version: string;
  last_synced_at: string | null;
}

export interface SuggestedMatchItem {
  canonical_id: string;
  preferred_name: string;
  score: number;
}

export interface RetiredCanonicalMatchContext {
  canonical_id: string;
  preferred_name: string;
  status: string;
}

export interface CandidateNormalizationContext {
  status: string;
  matching_method?: string | null;
  suggestions?: SuggestedMatchItem[];
  retired_canonical_match?: RetiredCanonicalMatchContext | null;
}

export interface CandidateSubmissionItem {
  submission_id: string;
  source_component: string;
  source_reference: string | null;
  submission_context: string | null;
  normalization_context: CandidateNormalizationContext | Record<string, unknown> | null;
  submission_method: SubmissionMethod;
  confidence_score: number | null;
  model_name: string | null;
  evidence_reference: string | null;
  submitted_by: string | null;
  created_at: string;
}

export interface CandidateEntityItem {
  candidate_entity_id: string;
  entity_type: CandidateEntityType;
  submitted_name: string;
  normalized_name: string;
  description: string | null;
  proposed_skill_type: string | null;
  proposed_skill_nature: string | null;
  proposed_domain_ids: string[];
  source_component: string | null;
  source_reference: string | null;
  submission_context: string | null;
  normalization_context: CandidateNormalizationContext | Record<string, unknown> | null;
  review_status: CandidateReviewStatus;
  resolution_outcome: CandidateResolutionOutcome | null;
  canonical_id: string | null;
  matched_entity_id: string | null;
  canonical_preferred_name: string | null;
  resolved_name: string | null;
  created_alias_id: string | null;
  assigned_domain_ids?: string[];
  created_alias_ids?: string[];
  review_note: string | null;
  submission_count: number;
  submitted_by: string | null;
  created_at: string;
  updated_at: string;
  reviewed_at: string | null;
  reviewed_by: string | null;
  submissions: CandidateSubmissionItem[];
}

export interface CandidateEntityListParams {
  limit?: number;
  offset?: number;
  entity_type?: CandidateEntityType;
  review_status?: CandidateReviewStatus;
  resolution_outcome?: CandidateResolutionOutcome;
  source_component?: string;
  search?: string;
  reviewed_after?: string;
}

export interface CandidateReviewAliasItem {
  alias_text: string;
  verification_status?: "VERIFIED" | "UNVERIFIED";
  source_id?: string | null;
}

export interface CandidateReviewExternalIdItem {
  source_id: string;
  external_identifier: string;
}

export interface CandidateEntityApproveNewPayload {
  action: "APPROVE_NEW";
  preferred_name?: string;
  description?: string | null;
  skill_type?: string;
  skill_nature?: string | null;
  domain_ids?: string[];
  aliases?: CandidateReviewAliasItem[];
  add_submitted_name_as_alias?: boolean;
  external_ids?: CandidateReviewExternalIdItem[];
  source_id?: string | null;
  review_note?: string | null;
}

export interface CandidateEntityMapExistingPayload {
  action: "MAP_EXISTING";
  target_entity_id?: string;
  canonical_id?: string;
  create_alias?: boolean;
  alias_name?: string;
  alias_text?: string;
  alias_verification_status?: "VERIFIED" | "UNVERIFIED";
  domain_ids?: string[];
  external_ids?: CandidateReviewExternalIdItem[];
  source_id?: string | null;
  review_note?: string | null;
}

export interface CandidateEntityRejectPayload {
  action: "REJECT";
  review_note: string;
}

export type CandidateEntityReviewPayload =
  | CandidateEntityApproveNewPayload
  | CandidateEntityMapExistingPayload
  | CandidateEntityRejectPayload;

export class SsksApiError extends Error {
  status: number;
  detail: string;
  errorCode?: string;
  payload?: Record<string, unknown> | null;

  constructor(
    message: string,
    options: {
      status: number;
      detail: string;
      errorCode?: string;
      payload?: Record<string, unknown> | null;
    },
  ) {
    super(message);
    this.name = "SsksApiError";
    this.status = options.status;
    this.detail = options.detail;
    this.errorCode = options.errorCode;
    this.payload = options.payload ?? null;
  }
}

export interface CandidateRelationshipItem {
  candidate_relationship_id: string;
  source_skill_id: string;
  target_skill_id: string;
  proposed_relationship_type: SkillRelationshipType;
  confidence_score: number | null;
  review_status: CandidateReviewStatus;
  source_id: string | null;
  review_note: string | null;
  evidence_description?: string | null;
  evidence_url?: string | null;
  reviewed_by?: string | null;
  canonical_relationship_id?: string | null;
  canonical_relationship?: SkillRelationshipItem | null;
  published_snapshot_version?: string | null;
  created_at: string;
  reviewed_at: string | null;
}

export interface ReviewCandidatePayload {
  action: "APPROVE" | "REJECT";
  source_skill_id?: string;
  target_skill_id?: string;
  relationship_type?: SkillRelationshipType;
  review_note?: string;
  evidence_description?: string;
  evidence_url?: string;
}

export interface SnapshotCounts {
  skills: number;
  aliases: number;
  relationships: number;
  domains: number;
  external_ids: number;
  sources: number;
}

export interface SnapshotMetadataItem {
  snapshot_id: string;
  consumer: string;
  version: string;
  generated_at: string;
  status: string;
  counts: SnapshotCounts;
}

export type EntityStatus = "ACTIVE" | "INACTIVE" | "RETIRED";
export type SkillType =
  | "PROGRAMMING_LANGUAGE"
  | "PROGRAMMING_SKILL"
  | "PROGRAMMING_PARADIGM"
  | "SOFTWARE_OR_TOOL"
  | "KNOWLEDGE"
  | "OTHER_SKILL";
export type SkillNature = "TECHNICAL" | "BEHAVIOURAL" | "OTHER";
export type AliasVerificationStatus = "VERIFIED" | "UNVERIFIED";

export interface SkillAliasItem {
  alias_id: string;
  skill_id: string;
  alias_text: string;
  normalized_alias: string;
  source_id: string | null;
  verification_status: AliasVerificationStatus;
}

export interface RoleAliasItem {
  alias_id: string;
  role_id: string;
  alias_text: string;
  normalized_alias: string;
  source_id: string | null;
  verification_status: AliasVerificationStatus;
}

export interface SkillExternalIdItem {
  external_id: string;
  skill_id: string;
  source_id: string;
  external_identifier: string;
}

export interface RoleExternalIdItem {
  external_id: string;
  role_id: string;
  source_id: string;
  external_identifier: string;
}

export interface CreateDomainPayload {
  domain_id?: string;
  name: string;
  code: string;
  description?: string;
  status?: string;
}

export interface UpdateDomainPayload {
  name?: string;
  code?: string;
  description?: string | null;
  status?: EntityStatus;
}

export interface CreateRolePayload {
  role_id?: string;
  preferred_name: string;
  description?: string;
  status?: string;
  domain_id?: string;
}

export interface UpdateRolePayload {
  preferred_name?: string;
  description?: string | null;
  status?: EntityStatus;
}

export interface CreateSkillPayload {
  skill_id?: string;
  preferred_name: string;
  description?: string;
  skill_type: string;
  skill_nature?: string;
  status?: string;
  domain_id?: string;
}

export interface UpdateSkillPayload {
  preferred_name?: string;
  description?: string | null;
  skill_type?: SkillType;
  skill_nature?: SkillNature | null;
  status?: EntityStatus;
}

export interface CreateRelationshipPayload {
  source_skill_id: string;
  target_skill_id: string;
  relationship_type: SkillRelationshipType;
  verification_status?: string;
  source_id?: string;
  evidence_note?: string;
  evidence_description?: string;
  evidence_url?: string;
  relationship_id?: string;
}

export interface UpdateRelationshipPayload {
  relationship_type?: SkillRelationshipType;
  verification_status?: "VERIFIED" | "UNVERIFIED";
  source_id?: string | null;
  evidence_note?: string | null;
  evidence_description?: string | null;
  evidence_url?: string | null;
}

export interface CreateAliasPayload {
  alias_text: string;
  source_id?: string | null;
  verification_status?: AliasVerificationStatus;
}

export interface UpdateAliasPayload {
  alias_text?: string;
  source_id?: string | null;
  verification_status?: AliasVerificationStatus;
}

// Safe wrapper around fetch providing meaningful diagnostic context if the network request fails.
async function safeFetch(url: string, init?: RequestInit): Promise<Response> {
  try {
    return await fetch(url, { credentials: "same-origin", ...init });
  } catch (err: unknown) {
    const errorMsg = err instanceof Error ? err.message : String(err);
    throw new SsksApiError(
      `Network connection error: Failed to reach backend at ${url} (${errorMsg}). Please check that the service is reachable.`,
      { status: 0, detail: errorMsg, errorCode: "NETWORK_ERROR" },
    );
  }
}

// Extracts structured HTTP error details (status, detail, error_code) from backend responses.
async function handleApiError(res: Response, defaultMessage: string): Promise<never> {
  let errorDetail = "";
  let parsedBody: Record<string, unknown> | null = null;
  try {
    const text = await res.text();
    try {
      const body = JSON.parse(text) as Record<string, unknown>;
      parsedBody = body;
      if (typeof body?.detail === "string") {
        errorDetail = body.detail;
      } else if (Array.isArray(body?.detail)) {
        errorDetail = body.detail
          .map((item: { loc?: (string | number)[]; msg?: string }) => {
            const field = item.loc && item.loc.length > 1 ? item.loc.slice(1).join(".") : "";
            return field ? `${field}: ${item.msg}` : (item.msg || "Invalid field");
          })
          .join("; ");
      } else if (body?.message) {
        errorDetail = String(body.message);
      }
    } catch {
      if (text && text.trim().length > 0 && text.length < 300) {
        errorDetail = text.trim();
      }
    }
  } catch {
    // Ignore body read errors
  }

  const statusText = res.statusText ? ` ${res.statusText}` : "";
  const suffix = `(HTTP ${res.status}${statusText})`;
  const finalMessage = errorDetail ? `${errorDetail} ${suffix}` : `${defaultMessage} ${suffix}`;
  throw new SsksApiError(finalMessage, {
    status: res.status,
    detail: errorDetail || defaultMessage,
    errorCode: typeof parsedBody?.error_code === "string" ? parsedBody.error_code : undefined,
    payload: parsedBody,
  });
}

// Fetches all canonical domains from the SSKS service.
export async function fetchSsksDomains(params?: { status?: string }): Promise<DomainItem[]> {
  const query = params?.status ? `?status=${encodeURIComponent(params.status)}` : "";
  const res = await safeFetch(resolveSsksUrl(`/ssks/domains${query}`), { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch domains (${res.status})`);
  }
  return res.json();
}

// Creates a new canonical domain in the SSKS knowledge base.
export async function createSsksDomain(payload: CreateDomainPayload): Promise<DomainItem> {
  const { domain_id, ...domainData } = payload;
  const bodyData = domain_id && domain_id.trim() ? { ...domainData, domain_id: domain_id.trim() } : domainData;
  const res = await safeFetch(resolveSsksUrl("/ssks/domains"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(bodyData),
  });
  if (!res.ok) {
    await handleApiError(res, "Failed to create domain");
  }
  return res.json();
}

// Associates a canonical skill with a domain.
export async function associateSkillDomain(
  skillId: string,
  domainId: string,
): Promise<{ skill_id: string; domain_id: string }> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/skills/${encodeURIComponent(skillId)}/domains/${encodeURIComponent(domainId)}`),
    { method: "PUT" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to associate skill with domain (${res.status})`);
  }
  return res.json();
}

// Associates a canonical role with a domain.
export async function associateRoleDomain(
  roleId: string,
  domainId: string,
): Promise<{ role_id: string; domain_id: string }> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/roles/${encodeURIComponent(roleId)}/domains/${encodeURIComponent(domainId)}`),
    { method: "PUT" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to associate role with domain (${res.status})`);
  }
  return res.json();
}

// Fetches canonical roles with optional filtering, search, and pagination.
export async function fetchSsksRoles(params?: {
  limit?: number;
  offset?: number;
  status?: string;
  domain_id?: string;
  search?: string;
}): Promise<RoleItem[]> {
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  if (params?.status) searchParams.set("status", params.status);
  if (params?.domain_id) searchParams.set("domain_id", params.domain_id);
  if (params?.search) searchParams.set("search", params.search);

  const query = searchParams.toString();
  const url = resolveSsksUrl(`/ssks/roles${query ? `?${query}` : ""}`);

  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch roles (${res.status})`);
  }
  return res.json();
}

// Retrieves all roles by paginating through all available pages.
export async function fetchSsksRolesAll(params?: {
  status?: string;
  domain_id?: string;
  search?: string;
}): Promise<RoleItem[]> {
  const allRoles: RoleItem[] = [];
  const pageSize = 500;
  let offset = 0;

  while (true) {
    const batch = await fetchSsksRoles({
      ...params,
      limit: pageSize,
      offset,
    });
    allRoles.push(...batch);
    if (batch.length < pageSize) {
      break;
    }
    offset += pageSize;
  }

  return allRoles;
}

// Creates a new canonical role, with optional automatic domain linking.
export async function createSsksRole(payload: CreateRolePayload): Promise<RoleItem> {
  const { domain_id, role_id, ...roleData } = payload;
  const bodyData = role_id && role_id.trim() ? { ...roleData, role_id: role_id.trim() } : roleData;
  const res = await safeFetch(resolveSsksUrl("/ssks/roles"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(bodyData),
  });
  if (!res.ok) {
    await handleApiError(res, "Failed to create role");
  }
  const createdRole: RoleItem = await res.json();

  if (domain_id && createdRole.role_id) {
    await associateRoleDomain(createdRole.role_id, domain_id);
  }

  return createdRole;
}

// Fetches canonical skills with optional filtering, search, and pagination.
export async function fetchSsksSkills(params?: {
  limit?: number;
  offset?: number;
  status?: string;
  skill_type?: string;
  skill_nature?: string;
  domain_id?: string;
  search?: string;
}): Promise<SkillItem[]> {
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  if (params?.status) searchParams.set("status", params.status);
  if (params?.skill_type) searchParams.set("skill_type", params.skill_type);
  if (params?.skill_nature) searchParams.set("skill_nature", params.skill_nature);
  if (params?.domain_id) searchParams.set("domain_id", params.domain_id);
  if (params?.search) searchParams.set("search", params.search);

  const query = searchParams.toString();
  const url = resolveSsksUrl(`/ssks/skills${query ? `?${query}` : ""}`);

  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch skills (${res.status})`);
  }
  return res.json();
}

// Retrieves all skills by paginating in chunks of 500 records.
export async function fetchSsksSkillsAll(params?: {
  status?: string;
  skill_type?: string;
  skill_nature?: string;
  domain_id?: string;
  search?: string;
}): Promise<SkillItem[]> {
  const allSkills: SkillItem[] = [];
  const pageSize = 500;
  let offset = 0;

  while (true) {
    const batch = await fetchSsksSkills({
      ...params,
      limit: pageSize,
      offset,
    });
    allSkills.push(...batch);
    if (batch.length < pageSize) {
      break;
    }
    offset += pageSize;
  }

  return allSkills;
}

// Creates a new canonical skill, with optional automatic domain linking.
export async function createSsksSkill(payload: CreateSkillPayload): Promise<SkillItem> {
  const { domain_id, skill_id, ...skillData } = payload;
  const bodyData = skill_id && skill_id.trim() ? { ...skillData, skill_id: skill_id.trim() } : skillData;
  const res = await safeFetch(resolveSsksUrl("/ssks/skills"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(bodyData),
  });
  if (!res.ok) {
    await handleApiError(res, "Failed to create skill");
  }
  const createdSkill: SkillItem = await res.json();

  if (domain_id && createdSkill.skill_id) {
    await associateSkillDomain(createdSkill.skill_id, domain_id);
  }

  return createdSkill;
}

// Fetches verified skill relationships from the knowledge graph.
export async function fetchSsksRelationships(params?: {
  limit?: number;
  offset?: number;
  source_skill_id?: string;
  target_skill_id?: string;
  relationship_type?: string;
  verification_status?: string;
  search?: string;
}): Promise<SkillRelationshipItem[]> {
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  if (params?.source_skill_id) searchParams.set("source_skill_id", params.source_skill_id);
  if (params?.target_skill_id) searchParams.set("target_skill_id", params.target_skill_id);
  if (params?.relationship_type) searchParams.set("relationship_type", params.relationship_type);
  if (params?.verification_status) searchParams.set("verification_status", params.verification_status);
  if (params?.search) searchParams.set("search", params.search);

  const query = searchParams.toString();
  const url = resolveSsksUrl(`/ssks/relationships${query ? `?${query}` : ""}`);

  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch relationships (${res.status})`);
  }
  return res.json();
}

// Retrieves all verified relationships by paginating in chunks of 500 records.
export async function fetchSsksRelationshipsAll(params?: {
  source_skill_id?: string;
  target_skill_id?: string;
  relationship_type?: string;
  verification_status?: string;
  search?: string;
}): Promise<SkillRelationshipItem[]> {
  const allRels: SkillRelationshipItem[] = [];
  const pageSize = 500;
  let offset = 0;

  while (true) {
    const batch = await fetchSsksRelationships({
      ...params,
      limit: pageSize,
      offset,
    });
    allRels.push(...batch);
    if (batch.length < pageSize) {
      break;
    }
    offset += pageSize;
  }

  return allRels;
}

// Creates a new verified skill relationship in the SSKS knowledge graph.
export async function createSsksRelationship(
  payload: CreateRelationshipPayload,
): Promise<SkillRelationshipItem> {
  const { relationship_id, ...relData } = payload;
  const bodyData =
    relationship_id && relationship_id.trim()
      ? { ...relData, relationship_id: relationship_id.trim() }
      : relData;
  const res = await safeFetch(resolveSsksUrl("/ssks/relationships"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(bodyData),
  });
  if (!res.ok) {
    await handleApiError(res, "Failed to create relationship");
  }
  return res.json();
}

// Fetches candidate relationships proposed for verification.
export async function fetchSsksCandidateRelationships(params?: {
  limit?: number;
  offset?: number;
  source_skill_id?: string;
  target_skill_id?: string;
  relationship_type?: string;
  review_status?: string;
}): Promise<CandidateRelationshipItem[]> {
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  if (params?.source_skill_id) searchParams.set("source_skill_id", params.source_skill_id);
  if (params?.target_skill_id) searchParams.set("target_skill_id", params.target_skill_id);
  if (params?.relationship_type) searchParams.set("relationship_type", params.relationship_type);
  if (params?.review_status) searchParams.set("review_status", params.review_status);

  const query = searchParams.toString();
  const url = `${API_BASE}/ssks/candidates/relationships${query ? `?${query}` : ""}`;

  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch candidate relationships (${res.status})`);
  }
  return res.json();
}

// Submits a review action (approve or reject) for a proposed candidate relationship.
export async function reviewCandidateRelationship(
  candidateRelationshipId: string,
  payload: ReviewCandidatePayload,
  reviewerId: string = "admin-reviewer",
): Promise<CandidateRelationshipItem> {
  const cleanId = encodeURIComponent(candidateRelationshipId.trim());
  const effectiveReviewerId = reviewerId && reviewerId.trim() ? reviewerId.trim() : "admin-reviewer";
  const url = `${API_BASE}/ssks/candidates/relationships/${cleanId}/review`;

  const res = await safeFetch(url, {
    method: "PATCH",
    headers: {
      "Content-Type": "application/json",
      "X-Reviewer-Id": effectiveReviewerId,
    },
    body: JSON.stringify(payload),
  });

  if (!res.ok) {
    await handleApiError(res, `Failed to review candidate relationship (${res.status})`);
  }

  return res.json();
}

// Fetches current published snapshot metadata and entity counts.
export async function fetchSsksSnapshotMetadata(
  consumer: string = "SkillGap",
): Promise<SnapshotMetadataItem> {
  const query = new URLSearchParams({ consumer }).toString();
  const res = await safeFetch(resolveSsksUrl(`/ssks/snapshots/metadata?${query}`), {
    cache: "no-store",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch snapshot metadata (${res.status})`);
  }
  return res.json();
}

// Fetches registered knowledge sources for alias/external ID attribution.
export async function fetchSsksSources(params?: {
  limit?: number;
  offset?: number;
  search?: string;
}): Promise<KnowledgeSourceItem[]> {
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  if (params?.search) searchParams.set("search", params.search);
  const query = searchParams.toString();
  const url = resolveSsksUrl(`/ssks/sources${query ? `?${query}` : ""}`);

  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch knowledge sources (${res.status})`);
  }
  return res.json();
}

// Fetches candidate skill and role entities with Phase 2 filtering and pagination.
export async function fetchSsksCandidateEntities(
  params?: CandidateEntityListParams,
): Promise<CandidateEntityItem[]> {
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  if (params?.entity_type) searchParams.set("entity_type", params.entity_type);
  if (params?.review_status) searchParams.set("review_status", params.review_status);
  if (params?.resolution_outcome) searchParams.set("resolution_outcome", params.resolution_outcome);
  if (params?.source_component && params.source_component.trim()) {
    searchParams.set("source_component", params.source_component.trim());
  }
  if (params?.search && params.search.trim()) {
    searchParams.set("search", params.search.trim());
  }
  if (params?.reviewed_after && params.reviewed_after.trim()) {
    searchParams.set("reviewed_after", params.reviewed_after.trim());
  }

  const query = searchParams.toString();
  const url = resolveSsksUrl(`/ssks/candidates/entities${query ? `?${query}` : ""}`);
  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch candidate entities (${res.status})`);
  }
  return res.json();
}

// Fetches full administrator detail and submission provenance for one candidate entity.
export async function fetchSsksCandidateEntityById(
  candidateEntityId: string,
): Promise<CandidateEntityItem> {
  const cleanId = encodeURIComponent(candidateEntityId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/candidates/entities/${cleanId}`), {
    cache: "no-store",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch candidate entity details (${res.status})`);
  }
  return res.json();
}

// Submits an admin-only Phase 3 review decision (APPROVE_NEW, MAP_EXISTING, or REJECT).
export async function reviewCandidateEntity(
  candidateEntityId: string,
  payload: CandidateEntityReviewPayload,
): Promise<CandidateEntityItem> {
  const cleanId = encodeURIComponent(candidateEntityId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/candidates/entities/${cleanId}/review`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to review candidate entity (${res.status})`);
  }
  return res.json();
}

// --- Canonical Shared Knowledge CRUD, Profile, Alias, Domain & Relationship APIs ---

export async function fetchSsksSkillById(skillId: string): Promise<SkillItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${encodeURIComponent(skillId)}`), {
    cache: "no-store",
  });
  if (!res.ok) await handleApiError(res, `Failed to fetch skill ${skillId} (${res.status})`);
  return res.json();
}

export async function updateSsksSkill(skillId: string, payload: UpdateSkillPayload): Promise<SkillItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${encodeURIComponent(skillId)}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await handleApiError(res, `Failed to update skill ${skillId}`);
  return res.json();
}

export async function retireSsksSkill(skillId: string): Promise<SkillItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${encodeURIComponent(skillId)}/retire`), {
    method: "POST",
  });
  if (!res.ok) await handleApiError(res, `Failed to retire skill ${skillId}`);
  return res.json();
}

export async function fetchSsksSkillDomains(skillId: string): Promise<DomainItem[]> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${encodeURIComponent(skillId)}/domains`), {
    cache: "no-store",
  });
  if (!res.ok) await handleApiError(res, `Failed to load domains for skill ${skillId}`);
  return res.json();
}

export async function removeSsksSkillDomain(skillId: string, domainId: string): Promise<void> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/skills/${encodeURIComponent(skillId)}/domains/${encodeURIComponent(domainId)}`),
    { method: "DELETE" },
  );
  if (!res.ok) await handleApiError(res, `Failed to remove domain ${domainId} from skill ${skillId}`);
}

export async function fetchSsksSkillAliases(skillId: string): Promise<SkillAliasItem[]> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/skills/${encodeURIComponent(skillId)}/aliases?limit=500`),
    { cache: "no-store" },
  );
  if (!res.ok) await handleApiError(res, `Failed to load aliases for skill ${skillId}`);
  return res.json();
}

export async function createSsksSkillAlias(
  skillId: string,
  payload: CreateAliasPayload,
): Promise<SkillAliasItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${encodeURIComponent(skillId)}/aliases`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await handleApiError(res, "Failed to create skill alias");
  return res.json();
}

export async function updateSsksSkillAlias(
  aliasId: string,
  payload: UpdateAliasPayload,
): Promise<SkillAliasItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/skills/${encodeURIComponent(aliasId)}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await handleApiError(res, "Failed to update skill alias");
  return res.json();
}

export async function verifySsksSkillAlias(
  aliasId: string,
  verificationStatus: AliasVerificationStatus,
): Promise<SkillAliasItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/skills/${encodeURIComponent(aliasId)}/verify`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ verification_status: verificationStatus }),
  });
  if (!res.ok) await handleApiError(res, "Failed to update skill alias verification status");
  return res.json();
}

export async function deleteSsksSkillAlias(aliasId: string): Promise<void> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/skills/${encodeURIComponent(aliasId)}`), {
    method: "DELETE",
  });
  if (!res.ok) await handleApiError(res, "Failed to delete skill alias");
}

export async function fetchSsksSkillExternalIds(skillId: string): Promise<SkillExternalIdItem[]> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/skills/${encodeURIComponent(skillId)}/external-ids?limit=500`),
    { cache: "no-store" },
  );
  if (!res.ok) await handleApiError(res, `Failed to load external IDs for skill ${skillId}`);
  return res.json();
}

export async function fetchSsksRoleById(roleId: string): Promise<RoleItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/roles/${encodeURIComponent(roleId)}`), {
    cache: "no-store",
  });
  if (!res.ok) await handleApiError(res, `Failed to fetch role ${roleId} (${res.status})`);
  return res.json();
}

export async function updateSsksRole(roleId: string, payload: UpdateRolePayload): Promise<RoleItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/roles/${encodeURIComponent(roleId)}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await handleApiError(res, `Failed to update role ${roleId}`);
  return res.json();
}

export async function retireSsksRole(roleId: string): Promise<RoleItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/roles/${encodeURIComponent(roleId)}/retire`), {
    method: "POST",
  });
  if (!res.ok) await handleApiError(res, `Failed to retire role ${roleId}`);
  return res.json();
}

export async function fetchSsksRoleDomains(roleId: string): Promise<DomainItem[]> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/roles/${encodeURIComponent(roleId)}/domains`), {
    cache: "no-store",
  });
  if (!res.ok) await handleApiError(res, `Failed to load domains for role ${roleId}`);
  return res.json();
}

export async function removeSsksRoleDomain(roleId: string, domainId: string): Promise<void> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/roles/${encodeURIComponent(roleId)}/domains/${encodeURIComponent(domainId)}`),
    { method: "DELETE" },
  );
  if (!res.ok) await handleApiError(res, `Failed to remove domain ${domainId} from role ${roleId}`);
}

export async function fetchSsksRoleAliases(roleId: string): Promise<RoleAliasItem[]> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/roles/${encodeURIComponent(roleId)}/aliases?limit=500`),
    { cache: "no-store" },
  );
  if (!res.ok) await handleApiError(res, `Failed to load aliases for role ${roleId}`);
  return res.json();
}

export async function createSsksRoleAlias(
  roleId: string,
  payload: CreateAliasPayload,
): Promise<RoleAliasItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/roles/${encodeURIComponent(roleId)}/aliases`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await handleApiError(res, "Failed to create role alias");
  return res.json();
}

export async function updateSsksRoleAlias(
  aliasId: string,
  payload: UpdateAliasPayload,
): Promise<RoleAliasItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/roles/${encodeURIComponent(aliasId)}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await handleApiError(res, "Failed to update role alias");
  return res.json();
}

export async function verifySsksRoleAlias(
  aliasId: string,
  verificationStatus: AliasVerificationStatus,
): Promise<RoleAliasItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/roles/${encodeURIComponent(aliasId)}/verify`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ verification_status: verificationStatus }),
  });
  if (!res.ok) await handleApiError(res, "Failed to update role alias verification status");
  return res.json();
}

export async function deleteSsksRoleAlias(aliasId: string): Promise<void> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/roles/${encodeURIComponent(aliasId)}`), {
    method: "DELETE",
  });
  if (!res.ok) await handleApiError(res, "Failed to delete role alias");
}

export async function fetchSsksRoleExternalIds(roleId: string): Promise<RoleExternalIdItem[]> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/roles/${encodeURIComponent(roleId)}/external-ids?limit=500`),
    { cache: "no-store" },
  );
  if (!res.ok) await handleApiError(res, `Failed to load external IDs for role ${roleId}`);
  return res.json();
}

export async function fetchSsksDomainById(domainId: string): Promise<DomainItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/domains/${encodeURIComponent(domainId)}`), {
    cache: "no-store",
  });
  if (!res.ok) await handleApiError(res, `Failed to fetch domain ${domainId} (${res.status})`);
  return res.json();
}

export async function updateSsksDomain(
  domainId: string,
  payload: UpdateDomainPayload,
): Promise<DomainItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/domains/${encodeURIComponent(domainId)}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) await handleApiError(res, `Failed to update domain ${domainId}`);
  return res.json();
}

export async function retireSsksDomain(domainId: string): Promise<DomainItem> {
  const res = await safeFetch(resolveSsksUrl(`/ssks/domains/${encodeURIComponent(domainId)}/retire`), {
    method: "POST",
  });
  if (!res.ok) await handleApiError(res, `Failed to retire domain ${domainId}`);
  return res.json();
}

export async function fetchSsksRelationshipById(
  relationshipId: string,
): Promise<SkillRelationshipItem> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/relationships/${encodeURIComponent(relationshipId)}`),
    { cache: "no-store" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch relationship ${relationshipId} (${res.status})`);
  }
  return res.json();
}

export async function updateSsksRelationship(
  relationshipId: string,
  payload: UpdateRelationshipPayload,
): Promise<SkillRelationshipItem> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/relationships/${encodeURIComponent(relationshipId)}`),
    {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(payload),
    },
  );
  if (!res.ok) await handleApiError(res, `Failed to update relationship ${relationshipId}`);
  return res.json();
}

export async function deleteSsksRelationship(relationshipId: string): Promise<void> {
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/relationships/${encodeURIComponent(relationshipId)}`),
    { method: "DELETE" },
  );
  if (!res.ok) await handleApiError(res, `Failed to delete relationship ${relationshipId}`);
}

