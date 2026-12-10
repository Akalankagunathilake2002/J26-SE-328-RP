import {
  ENTITY_STATUSES,
  SKILL_NATURES,
  SKILL_TYPES,
  SsksApiError,
  type DomainItem,
  type EntityStatus,
  type KnowledgeSourceItem,
  type RoleItem,
  type RoleUpdatePayload,
  type SkillItem,
  type SkillNature,
  type SkillType,
  type SkillUpdatePayload,
} from "@/lib/ssksApi";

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
