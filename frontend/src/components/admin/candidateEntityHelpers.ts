import {
  SsksApiError,
  type CandidateAnalysisItem,
  type CandidateBatchAnalyzeResponse,
  type CandidateEntityApproveNewPayload,
  type CandidateEntityItem,
  type CandidateEntityMapExistingPayload,
  type CandidateEntityRejectPayload,
  type CandidateEntityType,
  type CandidateNormalizationContext,
  type CandidateRecommendedOutcome,
  type CandidateResolutionOutcome,
  type CandidateReviewAliasItem,
  type CandidateReviewExternalIdItem,
  type CandidateReviewStatus,
  type RoleItem,
  type SkillItem,
} from "@/lib/ssksApi";

export const SKILL_TYPE_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "PROGRAMMING_LANGUAGE", label: "Programming Language" },
  { value: "PROGRAMMING_SKILL", label: "Programming Skill" },
  { value: "PROGRAMMING_PARADIGM", label: "Programming Paradigm" },
  { value: "SOFTWARE_OR_TOOL", label: "Software or Tool" },
  { value: "KNOWLEDGE", label: "Domain / Conceptual Knowledge" },
  { value: "OTHER_SKILL", label: "Other Skill" },
];

export const SKILL_NATURE_OPTIONS: ReadonlyArray<{ value: string; label: string }> = [
  { value: "TECHNICAL", label: "Technical" },
  { value: "BEHAVIOURAL", label: "Behavioural" },
  { value: "OTHER", label: "Other" },
];

export function normalizeConceptNameClient(value: string): string {
  return value.trim().replace(/\s+/g, " ").toLowerCase();
}

export function getNormalizationContext(
  raw: CandidateNormalizationContext | Record<string, unknown> | null | undefined,
): CandidateNormalizationContext | null {
  if (!raw || typeof raw !== "object") return null;
  const obj = raw as Record<string, unknown>;
  const status = typeof obj.status === "string" ? obj.status : "UNMATCHED";
  const matchingMethod = typeof obj.matching_method === "string" ? obj.matching_method : null;
  const suggestions = Array.isArray(obj.suggestions)
    ? obj.suggestions.filter(
        (item): item is { canonical_id: string; preferred_name: string; score: number } =>
          Boolean(
            item &&
              typeof item === "object" &&
              typeof (item as Record<string, unknown>).canonical_id === "string" &&
              typeof (item as Record<string, unknown>).preferred_name === "string",
          ),
      )
    : [];
  const retired =
    obj.retired_canonical_match && typeof obj.retired_canonical_match === "object"
      ? (obj.retired_canonical_match as {
          canonical_id: string;
          preferred_name: string;
          status: string;
        })
      : null;

  return {
    status,
    matching_method: matchingMethod,
    suggestions,
    retired_canonical_match: retired,
  };
}

export function formatReviewStatusLabel(status: CandidateReviewStatus): string {
  switch (status) {
    case "PENDING":
      return "Pending Review";
    case "APPROVED":
      return "Approved";
    case "REJECTED":
      return "Rejected";
    default:
      return status;
  }
}

export function formatResolutionOutcomeLabel(outcome: CandidateResolutionOutcome | null): string {
  switch (outcome) {
    case "NEW_CANONICAL":
      return "New Canonical Entity";
    case "MAPPED_EXISTING":
      return "Mapped to Existing";
    case "REJECTED":
      return "Rejected";
    default:
      return "Awaiting Review";
  }
}

export function formatSubmissionMethodLabel(method: string): string {
  switch (method) {
    case "MANUAL":
      return "Manual Submission";
    case "SERVICE":
      return "Service Pipeline";
    case "LLM_PROPOSAL":
      return "LLM Proposal";
    default:
      return method;
  }
}

export function formatShortDate(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
  });
}

export function formatDateTime(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString(undefined, {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export interface FormattedReviewError {
  title: string;
  message: string;
  guidance?: string;
  errorCode?: string;
  requiresRelogin: boolean;
  isForbidden: boolean;
  isConflict: boolean;
  isValidation: boolean;
}

function buildConflictGuidance(err: SsksApiError): string | undefined {
  const code = err.errorCode;
  const payload = err.payload || {};
  const entityStatus = typeof payload.entity_status === "string" ? payload.entity_status : null;
  if (code === "CANONICAL_ENTITY_EXISTS") {
    return "Choose 'Map to Existing Canonical Entity' instead, or provide a distinct canonical preferred name.";
  }
  if (code === "VERIFIED_ALIAS_EXISTS" || code === "ALIAS_ALREADY_ASSIGNED") {
    return entityStatus && entityStatus !== "ACTIVE"
      ? `The conflicting alias is currently verified on a ${entityStatus.toLowerCase()} entity. Use a different alias, mark it UNVERIFIED, or update that entity's aliases first.`
      : "Remove or adjust the conflicting alias, or map this candidate to the existing canonical entity.";
  }
  if (code === "EXTERNAL_ID_ALREADY_ASSIGNED") {
    return "Verify the external identifier is not already assigned to another canonical entity, or map this candidate to that entity instead.";
  }
  if (code === "CANDIDATE_ALREADY_REVIEWED") {
    return "Refresh the candidate queue to see the current resolution status.";
  }
  if (code === "CANONICAL_ID_CONFLICT") {
    return "Retry the approval once; if it persists, contact an administrator to inspect catalogue ID allocation.";
  }
  return undefined;
}

export function formatSsksReviewError(err: unknown): FormattedReviewError {
  if (err instanceof SsksApiError) {
    if (err.status === 401) {
      return {
        title: "Authentication Required",
        message: err.detail || "Your administrator session has expired. Please sign in again.",
        errorCode: err.errorCode,
        requiresRelogin: true,
        isForbidden: false,
        isConflict: false,
        isValidation: false,
      };
    }
    if (err.status === 403) {
      return {
        title: "Administrator Permission Required",
        message: err.detail || "Only authorised admin accounts may review or resolve candidate entities.",
        errorCode: err.errorCode,
        requiresRelogin: false,
        isForbidden: true,
        isConflict: false,
        isValidation: false,
      };
    }
    if (err.status === 409) {
      return {
        title: "Conflict Detected",
        message: err.detail || "This candidate or canonical entity conflicts with an existing record.",
        guidance: buildConflictGuidance(err),
        errorCode: err.errorCode,
        requiresRelogin: false,
        isForbidden: false,
        isConflict: true,
        isValidation: false,
      };
    }
    if (err.status === 422 || err.status === 400) {
      return {
        title: "Validation Error",
        message: err.detail || "Review payload failed validation. Check the highlighted fields.",
        errorCode: err.errorCode,
        requiresRelogin: false,
        isForbidden: false,
        isConflict: false,
        isValidation: true,
      };
    }
    if (err.status === 404) {
      return {
        title: "Resource Not Found",
        message: err.detail || "The candidate or selected target record could not be found.",
        requiresRelogin: false,
        isForbidden: false,
        isConflict: false,
        isValidation: false,
      };
    }
    if (err.status === 503) {
      return {
        title: "Service Unavailable (HTTP 503)",
        message: err.detail || "SSKS is temporarily unavailable. Please retry in a moment.",
        requiresRelogin: false,
        isForbidden: false,
        isConflict: false,
        isValidation: false,
      };
    }
    if (err.status >= 500) {
      const hasSpecificDetail =
        err.detail && err.detail.trim().toLowerCase() !== "internal server error";
      return {
        title: `Server Error (HTTP ${err.status})`,
        message: hasSpecificDetail
          ? err.detail
          : "SSKS encountered a backend error while processing candidate entities. Check SSKS logs and retry.",
        requiresRelogin: false,
        isForbidden: false,
        isConflict: false,
        isValidation: false,
      };
    }
    if (err.status === 0) {
      return {
        title: "Network Connection Error",
        message: err.message,
        requiresRelogin: false,
        isForbidden: false,
        isConflict: false,
        isValidation: false,
      };
    }
    return {
      title: `Request Failed (HTTP ${err.status})`,
      message: err.detail || err.message,
      requiresRelogin: false,
      isForbidden: false,
      isConflict: false,
      isValidation: false,
    };
  }

  return {
    title: "Unexpected Error",
    message: err instanceof Error ? err.message : "Failed to complete request.",
    requiresRelogin: false,
    isForbidden: false,
    isConflict: false,
    isValidation: false,
  };
}

export interface ApproveNewFormInput {
  entityType: CandidateEntityType;
  submittedName: string;
  preferredName: string;
  description: string;
  skillType: string;
  skillNature: string;
  domainIds: string[];
  addSubmittedNameAsAlias: boolean;
  aliases: CandidateReviewAliasItem[];
  externalIds: CandidateReviewExternalIdItem[];
  reviewNote: string;
}

export function validateApproveNewForm(input: ApproveNewFormInput): string | null {
  const cleanName = input.preferredName.trim();
  if (!cleanName) {
    return "Preferred canonical name is required.";
  }
  if (cleanName.length > 255) {
    return "Preferred canonical name must be 255 characters or fewer.";
  }
  if (/[\x00-\x1F\x7F]/.test(cleanName)) {
    return "Preferred canonical name must not contain control characters or line breaks.";
  }
  if (input.entityType === "SKILL" && !input.skillType.trim()) {
    return "Skill type is required when approving a new canonical skill.";
  }
  if (input.entityType === "ROLE" && input.domainIds.length > 1) {
    return "A canonical role can be associated with at most one domain.";
  }

  const cleanNorm = normalizeConceptNameClient(cleanName);
  const seenAliases = new Set<string>();
  for (const item of input.aliases) {
    const aliasText = item.alias_text.trim();
    if (!aliasText) {
      return "Every added alias row must have non-empty alias text (or remove the blank row).";
    }
    const aliasNorm = normalizeConceptNameClient(aliasText);
    if (aliasNorm === cleanNorm) {
      return `Alias '${aliasText}' matches the canonical preferred name and is redundant.`;
    }
    if (seenAliases.has(aliasNorm)) {
      return `Duplicate alias '${aliasText}' in explicit alias list.`;
    }
    seenAliases.add(aliasNorm);
  }

  const seenExt = new Set<string>();
  for (const ext of input.externalIds) {
    if (!ext.source_id.trim() || !ext.external_identifier.trim()) {
      return "Every external identifier row requires both a knowledge source and an identifier.";
    }
    const key = `${ext.source_id.trim()}::${ext.external_identifier.trim()}`;
    if (seenExt.has(key)) {
      return `Duplicate external identifier '${ext.external_identifier}' for the same source.`;
    }
    seenExt.add(key);
  }

  return null;
}

export function buildApproveNewPayload(input: ApproveNewFormInput): CandidateEntityApproveNewPayload {
  const preferredName = input.preferredName.trim();
  const submittedNorm = normalizeConceptNameClient(input.submittedName);
  const preferredNorm = normalizeConceptNameClient(preferredName);
  const includeSubmittedAsAlias = input.addSubmittedNameAsAlias && submittedNorm !== preferredNorm;

  const cleanAliases: CandidateReviewAliasItem[] = input.aliases
    .map((a) => ({
      alias_text: a.alias_text.trim(),
      verification_status: a.verification_status ?? "VERIFIED",
      source_id: a.source_id || null,
    }))
    .filter((a) => a.alias_text.length > 0);

  const cleanExts: CandidateReviewExternalIdItem[] = input.externalIds
    .map((e) => ({
      source_id: e.source_id.trim(),
      external_identifier: e.external_identifier.trim(),
    }))
    .filter((e) => e.source_id.length > 0 && e.external_identifier.length > 0);

  const uniqueDomains = Array.from(new Set(input.domainIds));
  const payload: CandidateEntityApproveNewPayload = {
    action: "APPROVE_NEW",
    preferred_name: preferredName,
    description: input.description.trim() || null,
    aliases: cleanAliases,
    add_submitted_name_as_alias: includeSubmittedAsAlias,
    external_ids: cleanExts,
    review_note: input.reviewNote.trim() || null,
  };

  if (input.entityType === "SKILL") {
    payload.skill_type = input.skillType.trim();
    payload.skill_nature = input.skillNature.trim() || null;
    payload.domain_ids = uniqueDomains;
  } else {
    payload.domain_id = uniqueDomains[0] ?? null;
    payload.domain_ids = uniqueDomains.slice(0, 1);
  }

  return payload;
}

export type CanonicalSearchTarget =
  | { kind: "SKILL"; item: SkillItem }
  | { kind: "ROLE"; item: RoleItem };

export function getCanonicalTargetId(target: CanonicalSearchTarget): string {
  return target.kind === "SKILL" ? target.item.skill_id : target.item.role_id;
}

export interface MapExistingFormInput {
  candidateEntityType: CandidateEntityType;
  target: CanonicalSearchTarget | null;
  createAlias: boolean;
  aliasName: string;
  aliasVerificationStatus: "VERIFIED" | "UNVERIFIED";
  domainIds: string[];
  reviewNote: string;
}

export function validateMapExistingForm(input: MapExistingFormInput): string | null {
  if (!input.target) {
    return "Select an active canonical target entity before continuing.";
  }
  if (input.target.kind !== input.candidateEntityType) {
    return `Cross-type mapping is not permitted (${input.candidateEntityType} cannot map to ${input.target.kind}).`;
  }
  if (input.target.item.status !== "ACTIVE") {
    return `Only ACTIVE canonical entities may be targeted (selected target status: ${input.target.item.status}).`;
  }
  if (input.candidateEntityType === "ROLE" && input.domainIds.length > 1) {
    return "A canonical role can be associated with at most one domain.";
  }
  if (input.createAlias) {
    const cleanAlias = input.aliasName.trim();
    if (!cleanAlias) {
      return "Enter an explicit synonym/alias name, or uncheck 'Create alias'.";
    }
    if (/[\x00-\x1F\x7F]/.test(cleanAlias)) {
      return "Alias name must not contain control characters or line breaks.";
    }
    if (normalizeConceptNameClient(cleanAlias) === normalizeConceptNameClient(input.target.item.preferred_name)) {
      return `Alias '${cleanAlias}' already matches the target canonical name '${input.target.item.preferred_name}'.`;
    }
  }
  return null;
}

export function buildMapExistingPayload(input: MapExistingFormInput): CandidateEntityMapExistingPayload {
  if (!input.target) {
    throw new Error("Target canonical entity is required.");
  }
  const targetId = getCanonicalTargetId(input.target);
  const uniqueDomains = Array.from(new Set(input.domainIds));
  const payload: CandidateEntityMapExistingPayload = {
    action: "MAP_EXISTING",
    target_entity_id: targetId,
    create_alias: input.createAlias,
    review_note: input.reviewNote.trim() || null,
  };

  if (input.candidateEntityType === "SKILL") {
    payload.domain_ids = uniqueDomains;
  } else if (uniqueDomains.length > 0) {
    payload.domain_id = uniqueDomains[0];
    payload.domain_ids = [uniqueDomains[0]];
  }

  if (input.createAlias) {
    payload.alias_name = input.aliasName.trim();
    payload.alias_verification_status = input.aliasVerificationStatus;
  }

  return payload;
}

export function validateRejectForm(reviewNote: string): string | null {
  if (!reviewNote.trim()) {
    return "A non-empty rejection reason is required for the audit log.";
  }
  return null;
}

export function buildRejectPayload(reviewNote: string): CandidateEntityRejectPayload {
  return {
    action: "REJECT",
    review_note: reviewNote.trim(),
  };
}

export function candidateStatusCounts(items: CandidateEntityItem[]): {
  pending: number;
  approved: number;
  rejected: number;
} {
  let pending = 0;
  let approved = 0;
  let rejected = 0;
  for (const item of items) {
    if (item.review_status === "PENDING") pending += 1;
    else if (item.review_status === "APPROVED") approved += 1;
    else if (item.review_status === "REJECTED") rejected += 1;
  }
  return { pending, approved, rejected };
}

export const MAX_AI_BATCH_SIZE = 5;
export const MAX_AI_BATCH_CEILING = 20;

export function extractEntityAnalysisMaxBatchSize(
  settingsResponse: { settings?: Array<{ setting_key: string; value: unknown }> } | null | undefined,
): number {
  const match = settingsResponse?.settings?.find(
    (s) => s.setting_key === "ENTITY_ANALYSIS_MAX_BATCH_SIZE",
  );
  if (!match) return MAX_AI_BATCH_SIZE;
  const parsed = Number(match.value);
  if (!Number.isSafeInteger(parsed) || parsed < 1) return MAX_AI_BATCH_SIZE;
  return Math.min(MAX_AI_BATCH_CEILING, parsed);
}

export function extractRelationshipAnalysisMaxBatchSize(
  settingsResponse: { settings?: Array<{ setting_key: string; value: unknown }> } | null | undefined,
): number {
  const match = settingsResponse?.settings?.find(
    (s) => s.setting_key === "RELATIONSHIP_ANALYSIS_MAX_BATCH_SIZE",
  );
  if (!match) return MAX_AI_BATCH_SIZE;
  const parsed = Number(match.value);
  if (!Number.isSafeInteger(parsed) || parsed < 1) return MAX_AI_BATCH_SIZE;
  return Math.min(MAX_AI_BATCH_CEILING, parsed);
}

export type AiAnalysisDisplayStatus =
  | "Not Analysed"
  | "Analysis Pending"
  | "Analysed"
  | "Analysis Failed";

export function isCandidateEligibleForAnalysis(cand: CandidateEntityItem): boolean {
  return cand.review_status === "PENDING" && !cand.is_quarantined;
}

export function formatAiAnalysisStatusLabel(
  analysis: CandidateAnalysisItem | null | undefined,
): AiAnalysisDisplayStatus {
  if (!analysis) return "Not Analysed";
  if (analysis.analysis_status === "PENDING") return "Analysis Pending";
  if (analysis.analysis_status === "FAILED") return "Analysis Failed";
  return "Analysed";
}

export function formatAiOutcomeLabel(outcome: CandidateRecommendedOutcome | null | undefined): string {
  switch (outcome) {
    case "MAP_EXISTING":
      return "Map to Existing";
    case "NEW_ENTITY":
      return "New Entity Proposal";
    case "REJECT":
      return "Reject Proposal";
    case "NEEDS_REVIEW":
      return "Needs Review";
    default:
      return "—";
  }
}

export function extractAiSupportingEvidence(analysis: CandidateAnalysisItem | null | undefined): {
  evidence: string[];
  suggestedDomains: string[];
  uncertaintyNotes: string | null;
  validationDowngraded: boolean;
} {
  if (!analysis || !analysis.supporting_evidence) {
    return { evidence: [], suggestedDomains: [], uncertaintyNotes: null, validationDowngraded: false };
  }
  if (Array.isArray(analysis.supporting_evidence)) {
    return {
      evidence: analysis.supporting_evidence.map(String),
      suggestedDomains: [],
      uncertaintyNotes: null,
      validationDowngraded: false,
    };
  }
  return {
    evidence: Array.isArray(analysis.supporting_evidence.evidence)
      ? analysis.supporting_evidence.evidence.map(String)
      : [],
    suggestedDomains: Array.isArray(analysis.supporting_evidence.suggested_domains)
      ? analysis.supporting_evidence.suggested_domains.map(String)
      : [],
    uncertaintyNotes: analysis.supporting_evidence.uncertainty_notes ?? null,
    validationDowngraded: Boolean(analysis.supporting_evidence.validation_downgraded),
  };
}

export function buildBatchAnalysisSummaryMessage(res: CandidateBatchAnalyzeResponse): string {
  const parts: string[] = [];
  if (res.completed_count > 0) parts.push(`${res.completed_count} analysed`);
  if (res.reused_count > 0) parts.push(`${res.reused_count} reused`);
  if (res.failed_count > 0) parts.push(`${res.failed_count} failed`);
  if (res.skipped_count > 0) parts.push(`${res.skipped_count} skipped`);
  const summary = parts.length > 0 ? parts.join(", ") : "0 processed";
  if (res.quota_exhausted) {
    return `AI batch stopped early (Gemini quota exhausted): ${summary}. Earlier completed results were preserved.`;
  }
  return `AI analysis batch complete: ${summary}.`;
}

export interface AiPrefillState {
  mode: "APPROVE_NEW" | "MAP_EXISTING" | "REJECT";
  suggestedCanonicalId?: string | null;
  suggestedCanonicalName?: string | null;
  suggestedDomains?: string[];
  reviewNote?: string;
}

export function buildAiPrefillState(analysis: CandidateAnalysisItem): AiPrefillState | null {
  if (analysis.analysis_status !== "COMPLETED" || !analysis.recommended_outcome) {
    return null;
  }
  const { suggestedDomains } = extractAiSupportingEvidence(analysis);
  if (analysis.recommended_outcome === "MAP_EXISTING") {
    const matchedAlt = (analysis.retrieved_candidates || []).find(
      (c) => c.canonical_id === analysis.suggested_canonical_id,
    );
    return {
      mode: "MAP_EXISTING",
      suggestedCanonicalId: analysis.suggested_canonical_id,
      suggestedCanonicalName: matchedAlt?.preferred_name ?? null,
      suggestedDomains,
      reviewNote: analysis.explanation ? `AI suggestion note: ${analysis.explanation}` : "",
    };
  }
  if (analysis.recommended_outcome === "NEW_ENTITY") {
    return {
      mode: "APPROVE_NEW",
      suggestedDomains,
      reviewNote: analysis.explanation ? `AI suggestion note: ${analysis.explanation}` : "",
    };
  }
  if (analysis.recommended_outcome === "REJECT") {
    return {
      mode: "REJECT",
      reviewNote: analysis.explanation || "",
    };
  }
  return null;
}
