import {
  SsksApiError,
  type EntityStatus,
  type SkillNature,
  type SkillRelationshipType,
  type SkillType,
} from "@/lib/ssksApi";

export const PAGE_SIZE_OPTIONS = [10, 25, 50] as const;
export type KnowledgePageSize = (typeof PAGE_SIZE_OPTIONS)[number];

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

export const RELATIONSHIP_TYPE_OPTIONS: {
  value: SkillRelationshipType;
  label: string;
  directionHint: string;
}[] = [
  { value: "PREREQUISITE_OF", label: "Prerequisite of", directionHint: "Source is a prerequisite for target" },
  { value: "PART_OF", label: "Part of", directionHint: "Source is part of target" },
  { value: "BROADER_THAN", label: "Broader than", directionHint: "Source is broader than target" },
  { value: "NARROWER_THAN", label: "Narrower than", directionHint: "Source is narrower than target" },
  { value: "EQUIVALENT_TO", label: "Equivalent to", directionHint: "Source is synonymous with target" },
  { value: "RELATED_TO", label: "Related to", directionHint: "Source is associated with target" },
];

export function formatEnumLabel(value: string | null | undefined): string {
  if (!value) return "Unspecified";
  return value
    .split("_")
    .map((part) => part.charAt(0) + part.slice(1).toLowerCase())
    .join(" ");
}

export function getStatusBadgeClass(status: string): string {
  if (status === "ACTIVE") return "bg-[#d0ffa4] text-ink border-ink";
  if (status === "INACTIVE") return "bg-[#ffde4d] text-ink border-ink";
  if (status === "RETIRED") return "bg-[#e4e4e7] text-ink/70 border-ink/50";
  return "bg-white text-ink border-ink";
}

export function getVerificationBadgeClass(status: string): string {
  return status === "VERIFIED"
    ? "bg-[#7df9ff] text-ink border-ink"
    : "bg-[#ffde4d] text-ink border-ink";
}

export function getRelationshipTypeBadgeClass(relType: string): string {
  switch (relType) {
    case "PREREQUISITE_OF":
      return "bg-[#ffb4d6] text-ink";
    case "PART_OF":
      return "bg-[#7df9ff] text-ink";
    case "BROADER_THAN":
    case "NARROWER_THAN":
      return "bg-[#ffe66d] text-ink";
    case "EQUIVALENT_TO":
      return "bg-[#d0ffa4] text-ink";
    default:
      return "bg-[#e2d9fc] text-ink";
  }
}

export function formatDateTimeShort(iso: string | null | undefined): string {
  if (!iso) return "—";
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString("en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export interface KnowledgeFormattedError {
  title: string;
  message: string;
  requiresRelogin: boolean;
}

export function formatKnowledgeError(err: unknown, fallback = "Request failed."): KnowledgeFormattedError {
  if (err instanceof SsksApiError) {
    if (err.status === 401) {
      return {
        title: "Authentication Required",
        message: err.detail || "Your administrator session has expired. Please sign in again.",
        requiresRelogin: true,
      };
    }
    if (err.status === 403) {
      return {
        title: "Administrator Permission Required",
        message: err.detail || "Administrator privileges are required to modify shared knowledge.",
        requiresRelogin: false,
      };
    }
    if (err.status === 404) {
      return {
        title: "Record Not Found",
        message: err.detail || "The requested canonical record could not be found.",
        requiresRelogin: false,
      };
    }
    if (err.status === 409) {
      return {
        title: "Conflict Detected",
        message: err.detail || "A conflicting canonical record or association already exists.",
        requiresRelogin: false,
      };
    }
    if (err.status === 422 || err.status === 400) {
      return {
        title: "Validation Error",
        message: err.detail || "Submitted fields failed backend validation.",
        requiresRelogin: false,
      };
    }
    if (err.status === 503) {
      return {
        title: "Service Unavailable (HTTP 503)",
        message: err.detail || "SSKS is unavailable through API Gateway. Check service status and retry.",
        requiresRelogin: false,
      };
    }
    if (err.status === 0) {
      return {
        title: "Network Connection Error",
        message: err.message,
        requiresRelogin: false,
      };
    }
    return {
      title: `Request Failed (HTTP ${err.status})`,
      message: err.detail || err.message || fallback,
      requiresRelogin: false,
    };
  }
  return {
    title: "Error",
    message: err instanceof Error ? err.message : fallback,
    requiresRelogin: false,
  };
}

/** Validates HTTP/HTTPS evidence URLs symmetrically with backend SkillRelationship validation. */
export function validateOptionalHttpUrl(raw: string): string | null {
  const cleaned = raw.trim();
  if (!cleaned) return null;
  try {
    const parsed = new URL(cleaned);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return "Evidence URL must use http:// or https://.";
    }
    return null;
  } catch {
    return "Evidence URL must be a valid HTTP or HTTPS URL (e.g. https://example.com/docs).";
  }
}

export function validateSkillFormInput(input: {
  skillId?: string;
  preferredName: string;
  skillType: string;
  isCreate: boolean;
}): string | null {
  if (input.isCreate && input.skillId && input.skillId.trim().length > 50) {
    return "Skill ID must be at most 50 characters.";
  }
  const name = input.preferredName.trim();
  if (!name) return "Preferred name is required.";
  if (name.length > 255) return "Preferred name must be 255 characters or fewer.";
  if (!input.skillType) return "Skill type is required.";
  return null;
}

export function validateRoleFormInput(input: {
  roleId?: string;
  preferredName: string;
  isCreate: boolean;
}): string | null {
  if (input.isCreate && input.roleId && input.roleId.trim().length > 50) {
    return "Role ID must be at most 50 characters.";
  }
  const name = input.preferredName.trim();
  if (!name) return "Preferred name is required.";
  if (name.length > 255) return "Preferred name must be 255 characters or fewer.";
  return null;
}

export function validateDomainFormInput(input: {
  domainId?: string;
  name: string;
  code: string;
  isCreate: boolean;
}): string | null {
  if (input.isCreate && input.domainId && input.domainId.trim().length > 50) {
    return "Domain ID must be at most 50 characters.";
  }
  if (!input.name.trim()) return "Domain name is required.";
  if (input.name.trim().length > 255) return "Domain name must be 255 characters or fewer.";
  if (!input.code.trim()) return "Domain code is required.";
  if (input.code.trim().length > 50) return "Domain code must be 50 characters or fewer.";
  return null;
}

export function validateRelationshipFormInput(input: {
  sourceSkillId: string;
  targetSkillId: string;
  relationshipType: string;
  evidenceUrl: string;
  isCreate: boolean;
}): string | null {
  if (input.isCreate) {
    if (!input.sourceSkillId.trim()) return "Source canonical skill is required.";
    if (!input.targetSkillId.trim()) return "Target canonical skill is required.";
    if (input.sourceSkillId.trim() === input.targetSkillId.trim()) {
      return "Source skill and target skill cannot be identical (self-reference is not permitted).";
    }
  }
  if (!input.relationshipType) return "Relationship type is required.";
  return validateOptionalHttpUrl(input.evidenceUrl);
}

/** Runs async worker tasks with bounded concurrency so page-level enrichment never bursts connections. */
export async function mapWithConcurrency<T, R>(
  items: T[],
  concurrency: number,
  worker: (item: T) => Promise<R>,
): Promise<PromiseSettledResult<R>[]> {
  const results: PromiseSettledResult<R>[] = new Array(items.length);
  let nextIndex = 0;

  async function runWorker() {
    while (nextIndex < items.length) {
      const idx = nextIndex++;
      try {
        const value = await worker(items[idx]);
        results[idx] = { status: "fulfilled", value };
      } catch (reason) {
        results[idx] = { status: "rejected", reason };
      }
    }
  }

  const count = Math.min(Math.max(1, concurrency), items.length);
  await Promise.all(Array.from({ length: count }, () => runWorker()));
  return results;
}

export function buildQuerySuffix(params: Record<string, string | number | undefined>): string {
  const sp = new URLSearchParams();
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && String(value).trim() !== "") {
      sp.set(key, String(value));
    }
  }
  const s = sp.toString();
  return s ? `?${s}` : "";
}
