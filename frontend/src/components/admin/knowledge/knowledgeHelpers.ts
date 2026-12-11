import {
  ENTITY_STATUSES,
  SKILL_NATURES,
  SKILL_RELATIONSHIP_TYPES,
  SKILL_TYPES,
  SsksApiError,
  VERIFICATION_STATUSES,
  type DomainItem,
  type EntityStatus,
  type KnowledgeSourceItem,
  type RoleItem,
  type RoleUpdatePayload,
  type SkillItem,
  type SkillNature,
  type SkillRelationshipItem,
  type SkillRelationshipType,
  type SkillType,
  type SkillUpdatePayload,
  type UpdateDomainPayload,
  type UpdateRelationshipPayload,
  type VerificationStatus,
} from "@/lib/ssksApi";

export const SKILL_RELATIONSHIP_TYPE_OPTIONS: { value: SkillRelationshipType; label: string }[] = [
  { value: "EQUIVALENT_TO", label: "Equivalent To" },
  { value: "BROADER_THAN", label: "Broader Than" },
  { value: "NARROWER_THAN", label: "Narrower Than" },
  { value: "PART_OF", label: "Part Of" },
  { value: "PREREQUISITE_OF", label: "Prerequisite Of" },
  { value: "RELATED_TO", label: "Related To" },
];

export const VERIFICATION_STATUS_OPTIONS: { value: VerificationStatus; label: string }[] = [
  { value: "VERIFIED", label: "Verified" },
  { value: "UNVERIFIED", label: "Unverified" },
];

export const SKILL_TYPE_OPTIONS: { value: SkillType; label: string }[] = [
  { value: "PROGRAMMING_LANGUAGE", label: "Programming Language" },
  { value: "PROGRAMMING_SKILL", label: "Programming Skill" },
  { value: "PROGRAMMING_PARADIGM", label: "Programming Paradigm" },
  { value: "SOFTWARE_OR_TOOL", label: "Software or Tool" },
  { value: "KNOWLEDGE", label: "Knowledge" },
  { value: "OTHER_SKILL", label: "Other Skill" },
];

export const SKILL_NATURE_OPTIONS: { value: SkillNature; label: string }[] = [
  { value: "TECHNICAL", label: "Technical" },
  { value: "BEHAVIOURAL", label: "Behavioural" },
  { value: "OTHER", label: "Other" },
];

export const ENTITY_STATUS_OPTIONS: { value: EntityStatus; label: string }[] = [
  { value: "ACTIVE", label: "Active" },
  { value: "INACTIVE", label: "Inactive" },
  { value: "RETIRED", label: "Retired" },
];

export function formatSkillType(value?: string | null): string {
  if (!value) return "Unspecified";
  const match = SKILL_TYPE_OPTIONS.find((opt) => opt.value === value);
  if (match) return match.label;
  return value.replace(/_/g, " ").toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatSkillNature(value?: string | null): string {
  if (!value) return "Unspecified";
  const match = SKILL_NATURE_OPTIONS.find((opt) => opt.value === value);
  if (match) return match.label;
  return value.replace(/_/g, " ").toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatRelationshipTypeLabel(value?: string | null): string {
  if (!value) return "Related";
  return value.replace(/_/g, " ").toLowerCase().replace(/\b\w/g, (c) => c.toUpperCase());
}

export function formatTimestamp(iso?: string | null): string {
  if (!iso) return "—";
  const date = new Date(iso);
  if (Number.isNaN(date.getTime())) return iso;
  return new Intl.DateTimeFormat("en-GB", {
    dateStyle: "medium",
    timeStyle: "short",
  }).format(date);
}

export function extractSsksErrorMessage(err: unknown, fallback: string): string {
  if (err instanceof SsksApiError) {
    if (err.status === 401) {
      return "Your admin session has expired. Please sign in again and retry.";
    }
    if (err.status === 403) {
      return "Admin authorization is required for this operation.";
    }
    return err.detail || err.message || fallback;
  }
  if (err instanceof Error && err.message.trim()) {
    return err.message;
  }
  return fallback;
}

export function buildDomainsMap(domains: DomainItem[]): Map<string, DomainItem> {
  return new Map(domains.map((d) => [d.domain_id, d]));
}

export function buildSourcesMap(sources: KnowledgeSourceItem[]): Map<string, KnowledgeSourceItem> {
  return new Map(sources.map((s) => [s.source_id, s]));
}

export interface SkillEditValues {
  preferred_name: string;
  description: string;
  skill_type: string;
  skill_nature: string;
  status: string;
}

export interface RoleEditValues {
  preferred_name: string;
  description: string;
  domain_id: string;
  status: string;
}

export type FieldErrors<T extends string> = Partial<Record<T, string>>;

export function validateSkillEditInput(
  values: SkillEditValues,
): FieldErrors<"preferred_name" | "skill_type" | "skill_nature" | "status"> {
  const errors: FieldErrors<"preferred_name" | "skill_type" | "skill_nature" | "status"> = {};
  const trimmedName = values.preferred_name.trim();
  if (!trimmedName) {
    errors.preferred_name = "Canonical skill name is required.";
  } else if (trimmedName.length > 255) {
    errors.preferred_name = "Canonical skill name must be 255 characters or fewer.";
  }

  if (!SKILL_TYPES.includes(values.skill_type as SkillType)) {
    errors.skill_type = "Please select a valid skill type.";
  }

  if (values.skill_nature && !SKILL_NATURES.includes(values.skill_nature as SkillNature)) {
    errors.skill_nature = "Please select a valid skill nature.";
  }

  if (!ENTITY_STATUSES.includes(values.status as EntityStatus)) {
    errors.status = "Please select a valid status.";
  }

  return errors;
}

export function buildSkillUpdatePayload(
  original: SkillItem,
  values: SkillEditValues,
): SkillUpdatePayload {
  const payload: SkillUpdatePayload = {};
  const trimmedName = values.preferred_name.trim();
  const normalizedDesc = values.description.trim() ? values.description.trim() : null;
  const normalizedNature = values.skill_nature ? (values.skill_nature as SkillNature) : null;

  if (trimmedName !== original.preferred_name) {
    payload.preferred_name = trimmedName;
  }
  if (normalizedDesc !== (original.description ?? null)) {
    payload.description = normalizedDesc;
  }
  if (values.skill_type !== original.skill_type) {
    payload.skill_type = values.skill_type as SkillType;
  }
  if (normalizedNature !== (original.skill_nature ?? null)) {
    payload.skill_nature = normalizedNature;
  }
  if (values.status !== original.status) {
    payload.status = values.status as EntityStatus;
  }

  return payload;
}

export function validateRoleEditInput(
  values: RoleEditValues,
): FieldErrors<"preferred_name" | "status"> {
  const errors: FieldErrors<"preferred_name" | "status"> = {};
  const trimmedName = values.preferred_name.trim();
  if (!trimmedName) {
    errors.preferred_name = "Canonical role name is required.";
  } else if (trimmedName.length > 255) {
    errors.preferred_name = "Canonical role name must be 255 characters or fewer.";
  }

  if (!ENTITY_STATUSES.includes(values.status as EntityStatus)) {
    errors.status = "Please select a valid status.";
  }

  return errors;
}

export function buildRoleUpdatePayload(
  original: RoleItem,
  values: RoleEditValues,
): RoleUpdatePayload {
  const payload: RoleUpdatePayload = {};
  const trimmedName = values.preferred_name.trim();
  const normalizedDesc = values.description.trim() ? values.description.trim() : null;
  const normalizedDomainId = values.domain_id.trim() ? values.domain_id.trim() : null;

  if (trimmedName !== original.preferred_name) {
    payload.preferred_name = trimmedName;
  }
  if (normalizedDesc !== (original.description ?? null)) {
    payload.description = normalizedDesc;
  }
  if (normalizedDomainId !== (original.domain_id ?? null)) {
    payload.domain_id = normalizedDomainId;
  }
  if (values.status !== original.status) {
    payload.status = values.status as EntityStatus;
  }

  return payload;
}

export function isValidHttpUrl(raw: string): boolean {
  const trimmed = raw.trim();
  if (!trimmed) return true;
  try {
    const parsed = new URL(trimmed);
    return (parsed.protocol === "http:" || parsed.protocol === "https:") && Boolean(parsed.host);
  } catch {
    return false;
  }
}

export interface RelationshipFormValues {
  source_skill_id: string;
  target_skill_id: string;
  relationship_type: string;
  verification_status: string;
  source_id: string;
  evidence_description: string;
  evidence_note: string;
  evidence_url: string;
}

export function validateRelationshipCreateInput(
  values: RelationshipFormValues,
): FieldErrors<
  "source_skill_id" | "target_skill_id" | "relationship_type" | "verification_status" | "evidence_url"
> {
  const errors: FieldErrors<
    "source_skill_id" | "target_skill_id" | "relationship_type" | "verification_status" | "evidence_url"
  > = {};

  if (!values.source_skill_id.trim()) {
    errors.source_skill_id = "Source skill is required.";
  }
  if (!values.target_skill_id.trim()) {
    errors.target_skill_id = "Target skill is required.";
  } else if (
    values.source_skill_id.trim() &&
    values.source_skill_id.trim() === values.target_skill_id.trim()
  ) {
    errors.target_skill_id = "Source and target skills must be different.";
  }

  if (!SKILL_RELATIONSHIP_TYPES.includes(values.relationship_type as SkillRelationshipType)) {
    errors.relationship_type = "Please select a valid SSKS relationship type.";
  }

  if (!VERIFICATION_STATUSES.includes(values.verification_status as VerificationStatus)) {
    errors.verification_status = "Please select a valid verification status.";
  }

  if (values.evidence_url.trim() && !isValidHttpUrl(values.evidence_url)) {
    errors.evidence_url = "Evidence URL must be a valid HTTP or HTTPS URL.";
  }

  return errors;
}

export function validateRelationshipUpdateInput(
  values: Omit<RelationshipFormValues, "source_skill_id" | "target_skill_id">,
): FieldErrors<"relationship_type" | "verification_status" | "evidence_url"> {
  const errors: FieldErrors<"relationship_type" | "verification_status" | "evidence_url"> = {};

  if (!SKILL_RELATIONSHIP_TYPES.includes(values.relationship_type as SkillRelationshipType)) {
    errors.relationship_type = "Please select a valid SSKS relationship type.";
  }

  if (!VERIFICATION_STATUSES.includes(values.verification_status as VerificationStatus)) {
    errors.verification_status = "Please select a valid verification status.";
  }

  if (values.evidence_url.trim() && !isValidHttpUrl(values.evidence_url)) {
    errors.evidence_url = "Evidence URL must be a valid HTTP or HTTPS URL.";
  }

  return errors;
}

export function buildRelationshipUpdatePayload(
  original: SkillRelationshipItem,
  values: Omit<RelationshipFormValues, "source_skill_id" | "target_skill_id">,
): UpdateRelationshipPayload {
  const payload: UpdateRelationshipPayload = {};
  const nextSourceId = values.source_id.trim() || null;
  const nextDesc = values.evidence_description.trim() || null;
  const nextNote = values.evidence_note.trim() || null;
  const nextUrl = values.evidence_url.trim() || null;

  if (values.relationship_type !== original.relationship_type) {
    payload.relationship_type = values.relationship_type as SkillRelationshipType;
  }
  if (values.verification_status !== original.verification_status) {
    payload.verification_status = values.verification_status as VerificationStatus;
  }
  if (nextSourceId !== (original.source_id ?? null)) {
    payload.source_id = nextSourceId;
  }
  if (nextDesc !== (original.evidence_description ?? null)) {
    payload.evidence_description = nextDesc;
  }
  if (nextNote !== (original.evidence_note ?? null)) {
    payload.evidence_note = nextNote;
  }
  if (nextUrl !== (original.evidence_url ?? null)) {
    payload.evidence_url = nextUrl;
  }

  return payload;
}

export interface AliasFormValues {
  alias_text: string;
  verification_status: string;
  source_id: string;
}

export function validateAliasInput(
  values: AliasFormValues,
): FieldErrors<"alias_text" | "verification_status"> {
  const errors: FieldErrors<"alias_text" | "verification_status"> = {};
  const trimmed = values.alias_text.trim();
  if (!trimmed) {
    errors.alias_text = "Alias text is required.";
  } else if (trimmed.length > 255) {
    errors.alias_text = "Alias text must be 255 characters or fewer.";
  }
  if (!VERIFICATION_STATUSES.includes(values.verification_status as VerificationStatus)) {
    errors.verification_status = "Please select a valid verification status.";
  }
  return errors;
}

export interface DomainFormValues {
  name: string;
  code: string;
  description: string;
  status: string;
}

export function validateDomainInput(
  values: DomainFormValues,
): FieldErrors<"name" | "code" | "description" | "status"> {
  const errors: FieldErrors<"name" | "code" | "description" | "status"> = {};
  const trimmedName = values.name.trim();
  const trimmedCode = values.code.trim();
  const trimmedDesc = values.description.trim();

  if (!trimmedName) {
    errors.name = "Domain name is required.";
  } else if (trimmedName.length > 255) {
    errors.name = "Domain name must be 255 characters or fewer.";
  }

  if (!trimmedCode) {
    errors.code = "Domain code is required.";
  } else if (!/^[A-Za-z0-9_-]{2,46}$/.test(trimmedCode)) {
    errors.code = "Domain code must be 2-46 alphanumeric, '_' or '-' characters.";
  }

  if (trimmedDesc.length < 10) {
    errors.description = "Domain description must be at least 10 characters.";
  }

  if (!ENTITY_STATUSES.includes(values.status as EntityStatus)) {
    errors.status = "Please select a valid status.";
  }
  return errors;
}

export function buildDomainUpdatePayload(
  original: DomainItem,
  values: DomainFormValues,
): UpdateDomainPayload {
  const payload: UpdateDomainPayload = {};
  const trimmedName = values.name.trim();
  const trimmedCode = values.code.trim();
  const normalizedDesc = values.description.trim() || null;

  if (trimmedName !== original.name) {
    payload.name = trimmedName;
  }
  if (trimmedCode !== original.code) {
    payload.code = trimmedCode;
  }
  if (normalizedDesc !== (original.description ?? null)) {
    payload.description = normalizedDesc;
  }
  if (values.status !== original.status) {
    payload.status = values.status as EntityStatus;
  }
  return payload;
}
