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
  domain_id: string | null;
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
export type CandidateAssessmentOutcome =
  | "RELATED_TO"
  | "NO_RELATION"
  | "INSUFFICIENT_EVIDENCE";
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
  proposed_domain_id?: string | null;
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
  assigned_domain_id?: string | null;
  assigned_domain_ids?: string[];
  created_alias_ids?: string[];
  review_note: string | null;
  submission_count: number;
  submitted_by: string | null;
  is_quarantined?: boolean;
  quarantine_reason?: string | null;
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
  domain_id?: string | null;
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
  domain_id?: string | null;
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
  review_status: CandidateReviewStatus | "ASSESSED";
  assessment_outcome?: CandidateAssessmentOutcome | null;
  source_id: string | null;
  review_note: string | null;
  evidence_description?: string | null;
  evidence_url?: string | null;
  reviewed_by?: string | null;
  canonical_relationship_id?: string | null;
  canonical_relationship?: SkillRelationshipItem | null;
  created_at: string;
  reviewed_at: string | null;
}

export interface ReviewCandidatePayload {
  action: "APPROVE" | "REJECT" | "ASSESS";
  assessment_outcome?: CandidateAssessmentOutcome;
  source_skill_id?: string;
  target_skill_id?: string;
  relationship_type?: SkillRelationshipType;
  review_note?: string;
  evidence_description?: string;
  evidence_url?: string;
}

export interface CreateDomainPayload {
  domain_id?: string;
  name: string;
  code: string;
  description?: string;
  status?: string;
}

export interface CreateRolePayload {
  role_id?: string;
  preferred_name: string;
  description?: string;
  status?: string;
  domain_id?: string;
}

export interface CreateSkillPayload {
  skill_id?: string;
  preferred_name: string;
  description?: string;
  skill_type: string;
  skill_nature?: string;
  status?: string;
  domain_id?: string;
  domain_ids?: string[];
}

export interface CreateRelationshipPayload {
  source_skill_id: string;
  target_skill_id: string;
  relationship_type: SkillRelationshipType;
  verification_status?: string;
  source_id?: string | null;
  evidence_note?: string | null;
  evidence_description?: string | null;
  evidence_url?: string | null;
  relationship_id?: string;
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
  const res = await safeFetch(resolveSsksUrl("/ssks/domains/"), {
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
  const url = resolveSsksUrl(
    `/ssks/skills/${encodeURIComponent(skillId)}/domains/${encodeURIComponent(domainId)}`,
  );
  const res = await safeFetch(url, {
    method: "PUT",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to associate skill with domain (${res.status})`);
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

// Creates a new canonical role with optional single-domain assignment.
export async function createSsksRole(payload: CreateRolePayload): Promise<RoleItem> {
  const { domain_id, role_id, ...roleData } = payload;
  const bodyData = {
    ...roleData,
    ...(role_id && role_id.trim() ? { role_id: role_id.trim() } : {}),
    ...(domain_id && domain_id.trim() ? { domain_id: domain_id.trim() } : {}),
  };
  const res = await safeFetch(resolveSsksUrl("/ssks/roles/"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(bodyData),
  });
  if (!res.ok) {
    await handleApiError(res, "Failed to create role");
  }
  return res.json();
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

// Creates a new canonical skill with atomic domain linking.
export async function createSsksSkill(payload: CreateSkillPayload): Promise<SkillItem> {
  const { domain_id, domain_ids, skill_id, ...skillData } = payload;
  const effectiveDomainIds =
    domain_ids && domain_ids.length > 0
      ? domain_ids
      : domain_id && domain_id.trim()
        ? [domain_id.trim()]
        : undefined;
  const bodyData: Record<string, unknown> = {
    ...skillData,
    ...(skill_id && skill_id.trim() ? { skill_id: skill_id.trim() } : {}),
    ...(effectiveDomainIds ? { domain_ids: effectiveDomainIds } : {}),
  };
  const res = await safeFetch(resolveSsksUrl("/ssks/skills/"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(bodyData),
  });
  if (!res.ok) {
    await handleApiError(res, "Failed to create skill");
  }
  return (await res.json()) as SkillItem;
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

export interface CandidateRelationshipListParams {
  limit?: number;
  offset?: number;
  source_skill_id?: string;
  target_skill_id?: string;
  relationship_type?: string;
  review_status?: string;
}

// Fetches candidate relationships proposed for verification.
export async function fetchSsksCandidateRelationships(
  params?: CandidateRelationshipListParams,
): Promise<CandidateRelationshipItem[]> {
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  if (params?.source_skill_id) searchParams.set("source_skill_id", params.source_skill_id);
  if (params?.target_skill_id) searchParams.set("target_skill_id", params.target_skill_id);
  if (params?.relationship_type) searchParams.set("relationship_type", params.relationship_type);
  if (params?.review_status) searchParams.set("review_status", params.review_status);

  const query = searchParams.toString();
  const url = resolveSsksUrl(`/ssks/candidates/relationships${query ? `?${query}` : ""}`);

  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch candidate relationships (${res.status})`);
  }
  return res.json();
}

// Fetches one server-side paginated slice of candidate relationships using limit+1 lookahead.
export async function fetchSsksCandidateRelationshipsPage(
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

  const url = resolveSsksUrl(`/ssks/candidates/relationships?${searchParams.toString()}`);
  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch candidate relationships (${res.status})`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as CandidateRelationshipItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
}


// Fetches full details and evidence for a single candidate relationship.
export async function fetchSsksCandidateRelationshipById(
  candidateRelationshipId: string,
): Promise<CandidateRelationshipItem> {
  const cleanId = encodeURIComponent(candidateRelationshipId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/candidates/relationships/${cleanId}`), {
    cache: "no-store",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch candidate relationship details (${res.status})`);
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
  const url = resolveSsksUrl(`/ssks/candidates/relationships/${cleanId}/review`);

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

// Fetches one server-side paginated slice of candidate entities using limit+1 lookahead.
export async function fetchSsksCandidateEntitiesPage(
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
  if (params?.search && params.search.trim()) {
    searchParams.set("search", params.search.trim());
  }
  if (params?.reviewed_after && params.reviewed_after.trim()) {
    searchParams.set("reviewed_after", params.reviewed_after.trim());
  }

  const url = resolveSsksUrl(`/ssks/candidates/entities?${searchParams.toString()}`);
  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch candidate entities (${res.status})`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as CandidateEntityItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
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
export const SKILL_TYPES = [
  "PROGRAMMING_LANGUAGE",
  "PROGRAMMING_SKILL",
  "PROGRAMMING_PARADIGM",
  "SOFTWARE_OR_TOOL",
  "KNOWLEDGE",
  "OTHER_SKILL",
] as const;
export type SkillType = (typeof SKILL_TYPES)[number];

export const SKILL_NATURES = ["TECHNICAL", "BEHAVIOURAL", "OTHER"] as const;
export type SkillNature = (typeof SKILL_NATURES)[number];

export const ENTITY_STATUSES = ["ACTIVE", "INACTIVE", "RETIRED"] as const;
export type EntityStatus = (typeof ENTITY_STATUSES)[number];

export type AliasVerificationStatus = "VERIFIED" | "UNVERIFIED";

export interface PaginatedListResult<T> {
  items: T[];
  totalCount: number | null;
  hasNextPage: boolean;
}

export interface SkillUpdatePayload {
  preferred_name?: string;
  description?: string | null;
  skill_type?: SkillType;
  skill_nature?: SkillNature | null;
  status?: EntityStatus;
}

export interface RoleUpdatePayload {
  preferred_name?: string;
  description?: string | null;
  domain_id?: string | null;
  status?: EntityStatus;
}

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

export function parseXTotalCount(headers: Headers): number | null {
  const raw = headers.get("x-total-count");
  if (!raw) return null;
  const parsed = Number.parseInt(raw.trim(), 10);
  return Number.isFinite(parsed) && parsed >= 0 ? parsed : null;
}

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

export type CandidateAnalysisStatus = "PENDING" | "COMPLETED" | "FAILED";
export type CandidateRecommendedOutcome = "MAP_EXISTING" | "NEW_ENTITY" | "REJECT" | "NEEDS_REVIEW";
export type CandidateBatchItemStatus =
  | "COMPLETED"
  | "REUSED_COMPLETED"
  | "FAILED"
  | "NOT_FOUND"
  | "SKIPPED_NON_PENDING"
  | "SKIPPED_QUARANTINED"
  | "SKIPPED_IN_PROGRESS"
  | "SKIPPED_QUOTA_EXHAUSTED";

export interface RetrievedCanonicalAlternative {
  canonical_id: string;
  preferred_name: string;
  skill_type?: string | null;
  domain_id?: string | null;
  description?: string | null;
  score?: number | null;
  match_source?: string | null;
}

export interface CandidateAnalysisItem {
  analysis_id: string;
  candidate_entity_id: string;
  entity_type: CandidateEntityType;
  content_hash: string;
  prompt_version: string;
  model_id: string;
  analysis_status: CandidateAnalysisStatus;
  recommended_outcome: CandidateRecommendedOutcome | null;
  suggested_canonical_id: string | null;
  confidence_score: number | null;
  explanation: string | null;
  supporting_evidence:
    | string[]
    | {
        evidence?: string[];
        suggested_domains?: string[];
        uncertainty_notes?: string | null;
        validation_downgraded?: boolean;
      }
    | null;
  retrieved_candidates: RetrievedCanonicalAlternative[] | null;
  analyzed_at: string;
  completed_at: string | null;
}

export interface CandidateAnalysisHistoryResponse {
  candidate_entity_id: string;
  total: number;
  items: CandidateAnalysisItem[];
}

export interface CandidateBatchAnalyzeItem {
  candidate_entity_id: string;
  status: CandidateBatchItemStatus;
  message: string | null;
  analysis: CandidateAnalysisItem | null;
}

export interface CandidateBatchAnalyzeResponse {
  total_requested: number;
  completed_count: number;
  reused_count: number;
  failed_count: number;
  skipped_count: number;
  quota_exhausted: boolean;
  results: CandidateBatchAnalyzeItem[];
}

export async function analyzeCandidateEntitiesBatch(
  candidateEntityIds: string[],
): Promise<CandidateBatchAnalyzeResponse> {
  const res = await safeFetch(resolveSsksUrl("/ssks/candidates/entities/analyze-batch"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ candidate_entity_ids: candidateEntityIds }),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to analyze candidate entities (${res.status})`);
  }
  return res.json();
}

export async function fetchCandidateEntityAnalyses(
  candidateEntityId: string,
  params?: { limit?: number; offset?: number },
): Promise<CandidateAnalysisHistoryResponse> {
  const cleanId = encodeURIComponent(candidateEntityId.trim());
  const searchParams = new URLSearchParams();
  if (params?.limit !== undefined) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  const query = searchParams.toString();
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/candidates/entities/${cleanId}/analyses${query ? `?${query}` : ""}`),
    { cache: "no-store" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch candidate analysis history (${res.status})`);
  }
  return res.json();
}

export async function fetchLatestCandidateEntityAnalysis(
  candidateEntityId: string,
): Promise<CandidateAnalysisItem | null> {
  const cleanId = encodeURIComponent(candidateEntityId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/candidates/entities/${cleanId}/analyses/latest`), {
    cache: "no-store",
  });
  if (res.status === 404) {
    return null;
  }
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch latest candidate analysis (${res.status})`);
  }
  return res.json();
}

// Fetches a single server-side paginated slice of skills using limit+1 lookahead and optional X-Total-Count.
export async function fetchSsksSkillsPage(params?: {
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

  const url = resolveSsksUrl(`/ssks/skills?${searchParams.toString()}`);
  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch skills (${res.status})`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as SkillItem[];
  const hasNextPage = rows.length > pageSize;
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage,
  };
}

// Fetches one canonical skill by ID.
export async function fetchSsksSkillById(skillId: string): Promise<SkillItem> {
  const cleanId = encodeURIComponent(skillId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${cleanId}`), { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch skill ${skillId} (${res.status})`);
  }
  return res.json();
}

// Updates editable metadata fields on a canonical skill (PATCH /ssks/skills/{skill_id}).
export async function updateSsksSkill(
  skillId: string,
  payload: SkillUpdatePayload,
): Promise<SkillItem> {
  const cleanId = encodeURIComponent(skillId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${cleanId}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to update skill (${res.status})`);
  }
  return res.json();
}

// Soft-retires a canonical skill while preserving historical references (POST /ssks/skills/{skill_id}/retire).
export async function retireSsksSkill(skillId: string): Promise<SkillItem> {
  const cleanId = encodeURIComponent(skillId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${cleanId}/retire`), {
    method: "POST",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to retire skill (${res.status})`);
  }
  return res.json();
}

// Fetches domains associated with a canonical skill.
export async function fetchSsksSkillDomains(skillId: string): Promise<DomainItem[]> {
  const cleanId = encodeURIComponent(skillId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${cleanId}/domains`), {
    cache: "no-store",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch domains for skill (${res.status})`);
  }
  return res.json();
}

// Fetches aliases attached to a canonical skill.
export async function fetchSsksSkillAliases(
  skillId: string,
  params?: { limit?: number; offset?: number },
): Promise<SkillAliasItem[]> {
  const cleanId = encodeURIComponent(skillId.trim());
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  const query = searchParams.toString();
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/skills/${cleanId}/aliases${query ? `?${query}` : ""}`),
    { cache: "no-store" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch skill aliases (${res.status})`);
  }
  return res.json();
}

// Fetches external source identifiers linked to a canonical skill.
export async function fetchSsksSkillExternalIds(
  skillId: string,
  params?: { limit?: number; offset?: number },
): Promise<SkillExternalIdItem[]> {
  const cleanId = encodeURIComponent(skillId.trim());
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  const query = searchParams.toString();
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/skills/${cleanId}/external-ids${query ? `?${query}` : ""}`),
    { cache: "no-store" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch skill external IDs (${res.status})`);
  }
  return res.json();
}

// Fetches relationships where the given skill is either the source or the target.
export async function fetchSsksRelationshipsForSkill(
  skillId: string,
  limit: number = 100,
): Promise<SkillRelationshipItem[]> {
  const [outgoing, incoming] = await Promise.all([
    fetchSsksRelationships({ source_skill_id: skillId, limit, offset: 0 }),
    fetchSsksRelationships({ target_skill_id: skillId, limit, offset: 0 }),
  ]);
  const deduped = new Map<string, SkillRelationshipItem>();
  for (const rel of [...outgoing, ...incoming]) {
    deduped.set(rel.relationship_id, rel);
  }
  return Array.from(deduped.values());
}

// Fetches a single server-side paginated slice of roles using limit+1 lookahead and optional X-Total-Count.
export async function fetchSsksRolesPage(params?: {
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

  const url = resolveSsksUrl(`/ssks/roles?${searchParams.toString()}`);
  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch roles (${res.status})`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as RoleItem[];
  const hasNextPage = rows.length > pageSize;
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage,
  };
}

// Fetches one canonical role by ID.
export async function fetchSsksRoleById(roleId: string): Promise<RoleItem> {
  const cleanId = encodeURIComponent(roleId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/roles/${cleanId}`), { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch role ${roleId} (${res.status})`);
  }
  return res.json();
}

// Updates editable metadata fields on a canonical role (PATCH /ssks/roles/{role_id}).
export async function updateSsksRole(
  roleId: string,
  payload: RoleUpdatePayload,
): Promise<RoleItem> {
  const cleanId = encodeURIComponent(roleId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/roles/${cleanId}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to update role (${res.status})`);
  }
  return res.json();
}

// Soft-retires a canonical role while preserving historical references (POST /ssks/roles/{role_id}/retire).
export async function retireSsksRole(roleId: string): Promise<RoleItem> {
  const cleanId = encodeURIComponent(roleId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/roles/${cleanId}/retire`), {
    method: "POST",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to retire role (${res.status})`);
  }
  return res.json();
}

// Fetches aliases attached to a canonical role.
export async function fetchSsksRoleAliases(
  roleId: string,
  params?: { limit?: number; offset?: number },
): Promise<RoleAliasItem[]> {
  const cleanId = encodeURIComponent(roleId.trim());
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  const query = searchParams.toString();
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/roles/${cleanId}/aliases${query ? `?${query}` : ""}`),
    { cache: "no-store" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch role aliases (${res.status})`);
  }
  return res.json();
}

// Fetches external source identifiers linked to a canonical role.
export async function fetchSsksRoleExternalIds(
  roleId: string,
  params?: { limit?: number; offset?: number },
): Promise<RoleExternalIdItem[]> {
  const cleanId = encodeURIComponent(roleId.trim());
  const searchParams = new URLSearchParams();
  if (params?.limit) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  const query = searchParams.toString();
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/roles/${cleanId}/external-ids${query ? `?${query}` : ""}`),
    { cache: "no-store" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch role external IDs (${res.status})`);
  }
  return res.json();
}

export const SKILL_RELATIONSHIP_TYPES: readonly SkillRelationshipType[] = [
  "EQUIVALENT_TO",
  "BROADER_THAN",
  "NARROWER_THAN",
  "PART_OF",
  "PREREQUISITE_OF",
  "RELATED_TO",
] as const;

export const VERIFICATION_STATUSES = ["VERIFIED", "UNVERIFIED"] as const;
export type VerificationStatus = (typeof VERIFICATION_STATUSES)[number];

export interface UpdateRelationshipPayload {
  relationship_type?: SkillRelationshipType;
  verification_status?: VerificationStatus;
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

export interface UpdateDomainPayload {
  name?: string;
  code?: string;
  description?: string | null;
  status?: EntityStatus;
}

// Fetches a single server-side paginated slice of relationships using limit+1 lookahead and optional X-Total-Count.
export async function fetchSsksRelationshipsPage(params?: {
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

  const url = resolveSsksUrl(`/ssks/relationships?${searchParams.toString()}`);
  const res = await safeFetch(url, { cache: "no-store" });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch relationships (${res.status})`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as SkillRelationshipItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
}


// Fetches a single skill relationship by UUID.
export async function fetchSsksRelationshipById(
  relationshipId: string,
): Promise<SkillRelationshipItem> {
  const cleanId = encodeURIComponent(relationshipId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/relationships/${cleanId}`), {
    cache: "no-store",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch relationship (${res.status})`);
  }
  return res.json();
}

// Updates permitted fields of an existing canonical skill relationship.
export async function updateSsksRelationship(
  relationshipId: string,
  payload: UpdateRelationshipPayload,
): Promise<SkillRelationshipItem> {
  const cleanId = encodeURIComponent(relationshipId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/relationships/${cleanId}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to update relationship (${res.status})`);
  }
  return res.json();
}

// Deletes a canonical skill relationship.
export async function deleteSsksRelationship(relationshipId: string): Promise<void> {
  const cleanId = encodeURIComponent(relationshipId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/relationships/${cleanId}`), {
    method: "DELETE",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to delete relationship (${res.status})`);
  }
}

// Creates a new alias associated with a canonical skill.
export async function createSsksSkillAlias(
  skillId: string,
  payload: CreateAliasPayload,
): Promise<SkillAliasItem> {
  const cleanId = encodeURIComponent(skillId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${cleanId}/aliases`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to create skill alias (${res.status})`);
  }
  return res.json();
}

// Updates permitted fields on a skill alias.
export async function updateSsksSkillAlias(
  aliasId: string,
  payload: UpdateAliasPayload,
): Promise<SkillAliasItem> {
  const cleanId = encodeURIComponent(aliasId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/skills/${cleanId}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to update skill alias (${res.status})`);
  }
  return res.json();
}

// Updates the verification status of a skill alias.
export async function verifySsksSkillAlias(
  aliasId: string,
  verificationStatus: AliasVerificationStatus,
): Promise<SkillAliasItem> {
  const cleanId = encodeURIComponent(aliasId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/skills/${cleanId}/verify`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ verification_status: verificationStatus }),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to verify skill alias (${res.status})`);
  }
  return res.json();
}

// Deletes a skill alias.
export async function deleteSsksSkillAlias(aliasId: string): Promise<void> {
  const cleanId = encodeURIComponent(aliasId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/skills/${cleanId}`), {
    method: "DELETE",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to delete skill alias (${res.status})`);
  }
}

// Creates a new alias associated with a canonical role.
export async function createSsksRoleAlias(
  roleId: string,
  payload: CreateAliasPayload,
): Promise<RoleAliasItem> {
  const cleanId = encodeURIComponent(roleId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/roles/${cleanId}/aliases`), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to create role alias (${res.status})`);
  }
  return res.json();
}

// Updates permitted fields on a role alias.
export async function updateSsksRoleAlias(
  aliasId: string,
  payload: UpdateAliasPayload,
): Promise<RoleAliasItem> {
  const cleanId = encodeURIComponent(aliasId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/roles/${cleanId}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to update role alias (${res.status})`);
  }
  return res.json();
}

// Updates the verification status of a role alias.
export async function verifySsksRoleAlias(
  aliasId: string,
  verificationStatus: AliasVerificationStatus,
): Promise<RoleAliasItem> {
  const cleanId = encodeURIComponent(aliasId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/roles/${cleanId}/verify`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ verification_status: verificationStatus }),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to verify role alias (${res.status})`);
  }
  return res.json();
}

// Deletes a role alias.
export async function deleteSsksRoleAlias(aliasId: string): Promise<void> {
  const cleanId = encodeURIComponent(aliasId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/aliases/roles/${cleanId}`), {
    method: "DELETE",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to delete role alias (${res.status})`);
  }
}

// Removes a domain association from a canonical skill.
export async function removeSsksSkillDomain(skillId: string, domainId: string): Promise<void> {
  const cleanSkill = encodeURIComponent(skillId.trim());
  const cleanDomain = encodeURIComponent(domainId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/skills/${cleanSkill}/domains/${cleanDomain}`), {
    method: "DELETE",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to remove domain association (${res.status})`);
  }
}

// Fetches one domain by ID.
export async function fetchSsksDomainById(domainId: string): Promise<DomainItem> {
  const cleanId = encodeURIComponent(domainId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/domains/${cleanId}`), {
    cache: "no-store",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch domain (${res.status})`);
  }
  return res.json();
}

// Updates permitted metadata fields on a canonical domain.
export async function updateSsksDomain(
  domainId: string,
  payload: UpdateDomainPayload,
): Promise<DomainItem> {
  const cleanId = encodeURIComponent(domainId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/domains/${cleanId}`), {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to update domain (${res.status})`);
  }
  return res.json();
}

// Soft-retires a canonical domain while preserving historical references.
export async function retireSsksDomain(domainId: string): Promise<DomainItem> {
  const cleanId = encodeURIComponent(domainId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/domains/${cleanId}/retire`), {
    method: "POST",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to retire domain (${res.status})`);
  }
  return res.json();
}

export type EmbeddingSyncStatus = "PENDING" | "STALE" | "READY" | "FAILED" | "NOT_REQUIRED";

export type EmbeddingJobStatus = "QUEUED" | "RUNNING" | "COMPLETED" | "PARTIAL" | "FAILED";
export type EmbeddingJobTriggerType = "PENDING_STALE" | "RETRY_FAILED" | "SINGLE_RETRY";

export interface SkillEmbeddingJobItem {
  job_id: string;
  embedding_model: string;
  model_revision: string;
  trigger_type: EmbeddingJobTriggerType | string;
  status: EmbeddingJobStatus | string;
  batch_size: number;
  total_eligible: number;
  processed_count: number;
  success_count: number;
  failed_count: number;
  remaining_count: number;
  progress_percent: number;
  triggered_by?: string | null;
  error_summary?: string | null;
  created_at: string;
  started_at?: string | null;
  completed_at?: string | null;
  updated_at: string;
}

export interface SkillEmbeddingFailureItem {
  skill_id: string;
  skill_name: string;
  sync_status: string;
  embedding_model: string;
  model_revision: string;
  retry_count: number;
  last_error?: string | null;
  requested_at: string;
  synced_at?: string | null;
}

export interface SkillEmbeddingFailureListParams {
  limit?: number;
  offset?: number;
  skill_id?: string;
}

export interface SkillEmbeddingLifecycleSummary {
  embedding_model: string;
  model_revision: string;
  embedding_dimension: number;
  total_active_skills: number;
  ready_count: number;
  pending_count: number;
  stale_count: number;
  failed_count: number;
  not_required_count: number;
  missing_status_count: number;
  last_synced_at: string | null;
  last_failure_at: string | null;
  latest_job?: SkillEmbeddingJobItem | null;
}

export interface SkillEmbeddingStatusItem {
  skill_id: string;
  embedding_model: string;
  model_revision: string;
  sync_status: EmbeddingSyncStatus | string;
  expected_text_hash: string | null;
  retry_count: number;
  next_retry_at: string | null;
  last_error: string | null;
  requested_at: string;
  synced_at: string | null;
}

export interface SkillEmbeddingStatusListParams {
  limit?: number;
  offset?: number;
  sync_status?: string;
  skill_id?: string;
}

export interface SkillEmbeddingRegenerateResult {
  requeued_count: number;
  skill_ids: string[];
}

export async function fetchSsksEmbeddingSummary(): Promise<SkillEmbeddingLifecycleSummary> {
  const res = await safeFetch(resolveSsksUrl("/ssks/embeddings/skills/summary"), {
    cache: "no-store",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to load embedding lifecycle summary (${res.status})`);
  }
  return res.json();
}

export async function fetchSsksEmbeddingStatusesPage(
  params?: SkillEmbeddingStatusListParams,
): Promise<PaginatedListResult<SkillEmbeddingStatusItem>> {
  const pageSize = Math.max(1, Math.min(params?.limit ?? 10, 499));
  const searchParams = new URLSearchParams();
  searchParams.set("limit", String(pageSize + 1));
  searchParams.set("offset", String(Math.max(0, params?.offset ?? 0)));
  if (params?.sync_status) searchParams.set("sync_status", params.sync_status);
  if (params?.skill_id) searchParams.set("skill_id", params.skill_id);

  const res = await safeFetch(
    resolveSsksUrl(`/ssks/embeddings/skills/status?${searchParams.toString()}`),
    { cache: "no-store" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to load embedding statuses (${res.status})`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as SkillEmbeddingStatusItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
}


export async function regenerateSsksSkillEmbedding(
  skillId: string,
): Promise<SkillEmbeddingStatusItem> {
  const cleanId = encodeURIComponent(skillId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/embeddings/skills/${cleanId}/regenerate`), {
    method: "POST",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to requeue skill embedding (${res.status})`);
  }
  return res.json();
}

export async function regenerateFailedSsksEmbeddings(): Promise<SkillEmbeddingRegenerateResult> {
  const res = await safeFetch(resolveSsksUrl("/ssks/embeddings/skills/regenerate-failed"), {
    method: "POST",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to requeue failed embeddings (${res.status})`);
  }
  return res.json();
}

export async function startSsksEmbeddingGenerationJob(): Promise<SkillEmbeddingJobItem> {
  const res = await safeFetch(resolveSsksUrl("/ssks/embeddings/jobs/generate"), {
    method: "POST",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to start embedding generation (${res.status})`);
  }
  return res.json();
}

export async function startSsksRetryFailedEmbeddingsJob(): Promise<SkillEmbeddingJobItem> {
  const res = await safeFetch(resolveSsksUrl("/ssks/embeddings/jobs/retry-failed"), {
    method: "POST",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to start failed embedding retry (${res.status})`);
  }
  return res.json();
}

export async function retrySsksSingleSkillEmbedding(
  skillId: string,
): Promise<SkillEmbeddingJobItem> {
  const cleanId = encodeURIComponent(skillId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/embeddings/skills/${cleanId}/retry`), {
    method: "POST",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to retry skill embedding (${res.status})`);
  }
  return res.json();
}

export async function fetchLatestSsksEmbeddingJob(): Promise<SkillEmbeddingJobItem | null> {
  const res = await safeFetch(resolveSsksUrl("/ssks/embeddings/jobs/latest"), {
    cache: "no-store",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to load latest embedding job (${res.status})`);
  }
  return res.json();
}

export async function fetchSsksEmbeddingJob(jobId: string): Promise<SkillEmbeddingJobItem> {
  const cleanId = encodeURIComponent(jobId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/embeddings/jobs/${cleanId}`), {
    cache: "no-store",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to load embedding job (${res.status})`);
  }
  return res.json();
}

export async function fetchSsksEmbeddingFailuresPage(
  params?: SkillEmbeddingFailureListParams,
): Promise<PaginatedListResult<SkillEmbeddingFailureItem>> {
  const pageSize = Math.max(1, Math.min(params?.limit ?? 10, 199));
  const searchParams = new URLSearchParams();
  searchParams.set("limit", String(pageSize + 1));
  searchParams.set("offset", String(Math.max(0, params?.offset ?? 0)));
  if (params?.skill_id) searchParams.set("skill_id", params.skill_id);

  const res = await safeFetch(
    resolveSsksUrl(`/ssks/embeddings/skills/failures?${searchParams.toString()}`),
    { cache: "no-store" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to load embedding failures (${res.status})`);
  }
  const totalCount = parseXTotalCount(res.headers);
  const rows = (await res.json()) as SkillEmbeddingFailureItem[];
  return {
    items: rows.slice(0, pageSize),
    totalCount,
    hasNextPage: rows.length > pageSize,
  };
}



export type SsksSettingValueType = "STRING" | "INTEGER" | "DECIMAL" | "BOOLEAN";
export type SsksSettingCategory =
  | "AI_PROVIDER"
  | "ENTITY_ANALYSIS"
  | "RELATIONSHIP_ANALYSIS";

export interface AiProviderStatus {
  provider: string;
  api_key_configured: boolean;
}

export interface SsksSystemSettingItem {
  setting_key: string;
  display_name: string;
  description: string;
  category: SsksSettingCategory;
  value: string | number | boolean;
  value_type: SsksSettingValueType;
  min_value: number | null;
  max_value: number | null;
  updated_at: string | null;
  updated_by: string | null;
}

export interface SsksSystemSettingsListResponse {
  settings: SsksSystemSettingItem[];
  ai_provider_status: AiProviderStatus;
}

export interface SsksSystemSettingUpdateResponse {
  setting: SsksSystemSettingItem;
  ai_provider_status: AiProviderStatus;
}

export async function fetchSsksSettings(): Promise<SsksSystemSettingsListResponse> {
  const res = await safeFetch(resolveSsksUrl("/ssks/settings"), {
    cache: "no-store",
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to load SSKS settings (${res.status})`);
  }
  return res.json();
}

export async function updateSsksSetting(
  settingKey: string,
  value: string | number | boolean,
): Promise<SsksSystemSettingUpdateResponse> {
  const cleanKey = encodeURIComponent(settingKey.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/settings/${cleanKey}`), {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ value }),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to update SSKS setting (${res.status})`);
  }
  return res.json();
}

export type RelationshipAnalysisStatus = "PENDING" | "COMPLETED" | "FAILED";
export type RelationshipAssessmentOutcome =
  | "PROPOSE_RELATIONSHIP"
  | "NO_RELATION"
  | "INSUFFICIENT_EVIDENCE"
  | "NEEDS_REVIEW";

export interface CandidateRelationshipAnalysisItem {
  analysis_id: string;
  candidate_relationship_id: string;
  content_hash: string;
  prompt_version: string;
  model_id: string;
  analysis_status: RelationshipAnalysisStatus;
  assessment_outcome: RelationshipAssessmentOutcome | null;
  suggested_relationship_type: SkillRelationshipType | null;
  confidence_score: number | null;
  explanation: string | null;
  supporting_evidence:
    | string[]
    | { evidence?: string[]; uncertainty_notes?: string | null; validation_downgraded?: boolean }
    | null;
  retrieved_context: Record<string, unknown> | null;
  analyzed_at: string;
  updated_at: string;
  completed_at: string | null;
}

export interface CandidateRelationshipAnalysisHistoryResponse {
  candidate_relationship_id: string;
  total: number;
  items: CandidateRelationshipAnalysisItem[];
}

export type RelationshipBatchItemStatus =
  | "COMPLETED"
  | "REUSED_COMPLETED"
  | "FAILED"
  | "NOT_FOUND"
  | "SKIPPED_NON_PENDING"
  | "SKIPPED_IN_PROGRESS"
  | "SKIPPED_QUOTA_EXHAUSTED";

export interface CandidateRelationshipBatchAnalyzeItem {
  candidate_relationship_id: string;
  status: RelationshipBatchItemStatus;
  message: string | null;
  analysis: CandidateRelationshipAnalysisItem | null;
}

export interface CandidateRelationshipBatchAnalyzeResponse {
  total_requested: number;
  completed_count: number;
  reused_count: number;
  failed_count: number;
  skipped_count: number;
  quota_exhausted: boolean;
  results: CandidateRelationshipBatchAnalyzeItem[];
}

export async function analyzeCandidateRelationshipsBatch(
  candidateRelationshipIds: string[],
): Promise<CandidateRelationshipBatchAnalyzeResponse> {
  const res = await safeFetch(resolveSsksUrl("/ssks/candidates/relationships/analyze-batch"), {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ candidate_relationship_ids: candidateRelationshipIds }),
  });
  if (!res.ok) {
    await handleApiError(res, `Failed to analyze candidate relationships (${res.status})`);
  }
  return res.json();
}

export async function fetchCandidateRelationshipAnalyses(
  candidateRelationshipId: string,
  params?: { limit?: number; offset?: number },
): Promise<CandidateRelationshipAnalysisHistoryResponse> {
  const cleanId = encodeURIComponent(candidateRelationshipId.trim());
  const searchParams = new URLSearchParams();
  if (params?.limit !== undefined) searchParams.set("limit", String(params.limit));
  if (params?.offset !== undefined) searchParams.set("offset", String(params.offset));
  const query = searchParams.toString();
  const res = await safeFetch(
    resolveSsksUrl(`/ssks/candidates/relationships/${cleanId}/analyses${query ? `?${query}` : ""}`),
    { cache: "no-store" },
  );
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch relationship analysis history (${res.status})`);
  }
  return res.json();
}

export async function fetchLatestCandidateRelationshipAnalysis(
  candidateRelationshipId: string,
): Promise<CandidateRelationshipAnalysisItem | null> {
  const cleanId = encodeURIComponent(candidateRelationshipId.trim());
  const res = await safeFetch(resolveSsksUrl(`/ssks/candidates/relationships/${cleanId}/analyses/latest`), {
    cache: "no-store",
  });
  if (res.status === 404) {
    return null;
  }
  if (!res.ok) {
    await handleApiError(res, `Failed to fetch latest relationship analysis (${res.status})`);
  }
  return res.json();
}
