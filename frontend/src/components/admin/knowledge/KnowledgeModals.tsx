"use client";

import { useState } from "react";
import { Loader2, X } from "lucide-react";

import {
  createSsksDomain,
  createSsksRelationship,
  createSsksRole,
  createSsksSkill,
  updateSsksDomain,
  updateSsksRelationship,
  updateSsksRole,
  updateSsksSkill,
  type DomainItem,
  type EntityStatus,
  type KnowledgeSourceItem,
  type RoleItem,
  type SkillItem,
  type SkillNature,
  type SkillRelationshipItem,
  type SkillRelationshipType,
  type SkillType,
} from "@/lib/ssksApi";
import {
  ENTITY_STATUS_OPTIONS,
  RELATIONSHIP_TYPE_OPTIONS,
  SKILL_NATURE_OPTIONS,
  SKILL_TYPE_OPTIONS,
  formatKnowledgeError,
  validateDomainFormInput,
  validateRelationshipFormInput,
  validateRoleFormInput,
  validateSkillFormInput,
} from "./knowledgeHelpers";
import { AsyncSkillPicker } from "./AsyncSkillPicker";

function ModalShell({
  title,
  subtitle,
  isSubmitting,
  onClose,
  children,
}: {
  title: string;
  subtitle?: string;
  isSubmitting: boolean;
  onClose: () => void;
  children: React.ReactNode;
}) {
  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4 overflow-y-auto"
      role="dialog"
      aria-modal="true"
    >
      <div className="my-auto w-full max-w-lg rounded-2xl border-2 border-ink bg-[#FAF8F5] p-5 shadow-[6px_6px_0px_#0d0d0d]">
        <div className="flex items-start justify-between gap-2 border-b-2 border-ink/15 pb-3">
          <div>
            <h3 className="text-base font-black text-ink">{title}</h3>
            {subtitle && <p className="mt-0.5 text-xs text-muted">{subtitle}</p>}
          </div>
          <button
            type="button"
            disabled={isSubmitting}
            onClick={onClose}
            className="rounded-lg p-1 text-muted hover:bg-black/5 hover:text-ink cursor-pointer"
          >
            <X className="size-4" />
          </button>
        </div>
        <div className="mt-4">{children}</div>
      </div>
    </div>
  );
}

// --- Skill Create / Edit Modal ---

export function SkillFormModal({
  mode,
  initialSkill,
  domains,
  onClose,
  onSuccess,
}: {
  mode: "create" | "edit";
  initialSkill?: SkillItem | null;
  domains: DomainItem[];
  onClose: () => void;
  onSuccess: (skill: SkillItem) => void;
}) {
  const [skillId, setSkillId] = useState("");
  const [preferredName, setPreferredName] = useState(initialSkill?.preferred_name ?? "");
  const [description, setDescription] = useState(initialSkill?.description ?? "");
  const [skillType, setSkillType] = useState<SkillType>(
    (initialSkill?.skill_type as SkillType) || "PROGRAMMING_SKILL",
  );
  const [skillNature, setSkillNature] = useState<string>(initialSkill?.skill_nature ?? "");
  const [status, setStatus] = useState<EntityStatus>(
    (initialSkill?.status as EntityStatus) || "ACTIVE",
  );
  const [domainId, setDomainId] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeDomains = domains.filter((d) => d.status === "ACTIVE");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const validationErr = validateSkillFormInput({
      skillId,
      preferredName,
      skillType,
      isCreate: mode === "create",
    });
    if (validationErr) {
      setError(validationErr);
      return;
    }

    setIsSubmitting(true);
    setError(null);
    try {
      let saved: SkillItem;
      if (mode === "create") {
        saved = await createSsksSkill({
          skill_id: skillId.trim() || undefined,
          preferred_name: preferredName.trim(),
          description: description.trim() || undefined,
          skill_type: skillType,
          skill_nature: skillNature || undefined,
          status,
          domain_id: domainId || undefined,
        });
      } else {
        saved = await updateSsksSkill(initialSkill!.skill_id, {
          preferred_name: preferredName.trim(),
          description: description.trim() || null,
          skill_type: skillType,
          skill_nature: (skillNature || null) as SkillNature | null,
          status,
        });
      }
      onSuccess(saved);
    } catch (err) {
      setError(formatKnowledgeError(err, "Failed to save skill.").message);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <ModalShell
      title={mode === "create" ? "Create Canonical Skill" : `Edit Skill ${initialSkill?.skill_id}`}
      subtitle="SSKS enforces normalized preferred-name uniqueness across canonical skills."
      isSubmitting={isSubmitting}
      onClose={onClose}
    >
      <form onSubmit={handleSubmit} className="space-y-3 text-xs">
        {error && (
          <div className="rounded-lg border-2 border-ink bg-[#ffbaba] p-2.5 font-bold text-ink">
            {error}
          </div>
        )}

        {mode === "create" && (
          <div>
            <label className="block font-black text-ink">Custom Skill ID (optional)</label>
            <input
              type="text"
              value={skillId}
              disabled={isSubmitting}
              onChange={(e) => setSkillId(e.target.value)}
              placeholder="Leave blank to auto-generate (e.g. SK-001887)"
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 font-mono text-xs text-ink"
            />
          </div>
        )}

        <div>
          <label className="block font-black text-ink">
            Preferred Name <span className="text-red-600">*</span>
          </label>
          <input
            type="text"
            value={preferredName}
            disabled={isSubmitting}
            onChange={(e) => setPreferredName(e.target.value)}
            placeholder="e.g. Apache Kafka"
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 font-bold text-ink"
          />
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="block font-black text-ink">
              Skill Type <span className="text-red-600">*</span>
            </label>
            <select
              value={skillType}
              disabled={isSubmitting}
              onChange={(e) => setSkillType(e.target.value as SkillType)}
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 font-bold text-ink"
            >
              {SKILL_TYPE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block font-black text-ink">Skill Nature</label>
            <select
              value={skillNature}
              disabled={isSubmitting}
              onChange={(e) => setSkillNature(e.target.value)}
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 font-bold text-ink"
            >
              <option value="">Unspecified</option>
              {SKILL_NATURE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="block font-black text-ink">Lifecycle Status</label>
            <select
              value={status}
              disabled={isSubmitting}
              onChange={(e) => setStatus(e.target.value as EntityStatus)}
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 font-bold text-ink"
            >
              {ENTITY_STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>

          {mode === "create" && (
            <div>
              <label className="block font-black text-ink">Initial Domain (optional)</label>
              <select
                value={domainId}
                disabled={isSubmitting}
                onChange={(e) => setDomainId(e.target.value)}
                className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 font-bold text-ink"
              >
                <option value="">None</option>
                {activeDomains.map((d) => (
                  <option key={d.domain_id} value={d.domain_id}>
                    {d.name} ({d.code})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        <div>
          <label className="block font-black text-ink">Description</label>
          <textarea
            rows={3}
            value={description}
            disabled={isSubmitting}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Concise definition of the canonical skill..."
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs text-ink"
          />
        </div>

        <div className="flex justify-end gap-2 border-t-2 border-ink/15 pt-3">
          <button
            type="button"
            disabled={isSubmitting}
            onClick={onClose}
            className="rounded-lg border-2 border-ink bg-white px-3.5 py-2 font-bold text-ink cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSubmitting}
            className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#D0FFA4] px-4 py-2 font-black text-ink shadow-[2px_2px_0px_#0d0d0d] cursor-pointer disabled:opacity-50"
          >
            {isSubmitting && <Loader2 className="size-3.5 animate-spin" />}
            {mode === "create" ? "Create Skill" : "Save Changes"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

// --- Role Create / Edit Modal ---

export function RoleFormModal({
  mode,
  initialRole,
  domains,
  onClose,
  onSuccess,
}: {
  mode: "create" | "edit";
  initialRole?: RoleItem | null;
  domains: DomainItem[];
  onClose: () => void;
  onSuccess: (role: RoleItem) => void;
}) {
  const [roleId, setRoleId] = useState("");
  const [preferredName, setPreferredName] = useState(initialRole?.preferred_name ?? "");
  const [description, setDescription] = useState(initialRole?.description ?? "");
  const [status, setStatus] = useState<EntityStatus>(
    (initialRole?.status as EntityStatus) || "ACTIVE",
  );
  const [domainId, setDomainId] = useState("");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const activeDomains = domains.filter((d) => d.status === "ACTIVE");

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const validationErr = validateRoleFormInput({
      roleId,
      preferredName,
      isCreate: mode === "create",
    });
    if (validationErr) {
      setError(validationErr);
      return;
    }

    setIsSubmitting(true);
    setError(null);
    try {
      let saved: RoleItem;
      if (mode === "create") {
        saved = await createSsksRole({
          role_id: roleId.trim() || undefined,
          preferred_name: preferredName.trim(),
          description: description.trim() || undefined,
          status,
          domain_id: domainId || undefined,
        });
      } else {
        saved = await updateSsksRole(initialRole!.role_id, {
          preferred_name: preferredName.trim(),
          description: description.trim() || null,
          status,
        });
      }
      onSuccess(saved);
    } catch (err) {
      setError(formatKnowledgeError(err, "Failed to save role.").message);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <ModalShell
      title={mode === "create" ? "Create Canonical Role" : `Edit Role ${initialRole?.role_id}`}
      subtitle="Roles do not carry skill-specific classification fields."
      isSubmitting={isSubmitting}
      onClose={onClose}
    >
      <form onSubmit={handleSubmit} className="space-y-3 text-xs">
        {error && (
          <div className="rounded-lg border-2 border-ink bg-[#ffbaba] p-2.5 font-bold text-ink">
            {error}
          </div>
        )}

        {mode === "create" && (
          <div>
            <label className="block font-black text-ink">Custom Role ID (optional)</label>
            <input
              type="text"
              value={roleId}
              disabled={isSubmitting}
              onChange={(e) => setRoleId(e.target.value)}
              placeholder="Leave blank to auto-generate (e.g. RL-000095)"
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 font-mono text-xs text-ink"
            />
          </div>
        )}

        <div>
          <label className="block font-black text-ink">
            Preferred Name <span className="text-red-600">*</span>
          </label>
          <input
            type="text"
            value={preferredName}
            disabled={isSubmitting}
            onChange={(e) => setPreferredName(e.target.value)}
            placeholder="e.g. Platform Engineer"
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 font-bold text-ink"
          />
        </div>

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="block font-black text-ink">Lifecycle Status</label>
            <select
              value={status}
              disabled={isSubmitting}
              onChange={(e) => setStatus(e.target.value as EntityStatus)}
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 font-bold text-ink"
            >
              {ENTITY_STATUS_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
          </div>
          {mode === "create" && (
            <div>
              <label className="block font-black text-ink">Initial Domain (optional)</label>
              <select
                value={domainId}
                disabled={isSubmitting}
                onChange={(e) => setDomainId(e.target.value)}
                className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 font-bold text-ink"
              >
                <option value="">None</option>
                {activeDomains.map((d) => (
                  <option key={d.domain_id} value={d.domain_id}>
                    {d.name} ({d.code})
                  </option>
                ))}
              </select>
            </div>
          )}
        </div>

        <div>
          <label className="block font-black text-ink">Description</label>
          <textarea
            rows={3}
            value={description}
            disabled={isSubmitting}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Primary responsibilities and role scope..."
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs text-ink"
          />
        </div>

        <div className="flex justify-end gap-2 border-t-2 border-ink/15 pt-3">
          <button
            type="button"
            disabled={isSubmitting}
            onClick={onClose}
            className="rounded-lg border-2 border-ink bg-white px-3.5 py-2 font-bold text-ink cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSubmitting}
            className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#D0FFA4] px-4 py-2 font-black text-ink shadow-[2px_2px_0px_#0d0d0d] cursor-pointer disabled:opacity-50"
          >
            {isSubmitting && <Loader2 className="size-3.5 animate-spin" />}
            {mode === "create" ? "Create Role" : "Save Changes"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

// --- Domain Create / Edit Modal ---

export function DomainFormModal({
  mode,
  initialDomain,
  onClose,
  onSuccess,
}: {
  mode: "create" | "edit";
  initialDomain?: DomainItem | null;
  onClose: () => void;
  onSuccess: (domain: DomainItem) => void;
}) {
  const [domainId, setDomainId] = useState("");
  const [name, setName] = useState(initialDomain?.name ?? "");
  const [code, setCode] = useState(initialDomain?.code ?? "");
  const [description, setDescription] = useState(initialDomain?.description ?? "");
  const [status, setStatus] = useState<EntityStatus>(
    (initialDomain?.status as EntityStatus) || "ACTIVE",
  );
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const validationErr = validateDomainFormInput({
      domainId,
      name,
      code,
      isCreate: mode === "create",
    });
    if (validationErr) {
      setError(validationErr);
      return;
    }

    setIsSubmitting(true);
    setError(null);
    try {
      let saved: DomainItem;
      if (mode === "create") {
        saved = await createSsksDomain({
          domain_id: domainId.trim() || undefined,
          name: name.trim(),
          code: code.trim().toUpperCase(),
          description: description.trim() || undefined,
          status,
        });
      } else {
        saved = await updateSsksDomain(initialDomain!.domain_id, {
          name: name.trim(),
          code: code.trim().toUpperCase(),
          description: description.trim() || null,
          status,
        });
      }
      onSuccess(saved);
    } catch (err) {
      setError(formatKnowledgeError(err, "Failed to save domain.").message);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <ModalShell
      title={mode === "create" ? "Create Canonical Domain" : `Edit Domain ${initialDomain?.domain_id}`}
      subtitle="Domain codes must be unique across SSKS."
      isSubmitting={isSubmitting}
      onClose={onClose}
    >
      <form onSubmit={handleSubmit} className="space-y-3 text-xs">
        {error && (
          <div className="rounded-lg border-2 border-ink bg-[#ffbaba] p-2.5 font-bold text-ink">
            {error}
          </div>
        )}

        {mode === "create" && (
          <div>
            <label className="block font-black text-ink">Custom Domain ID (optional)</label>
            <input
              type="text"
              value={domainId}
              disabled={isSubmitting}
              onChange={(e) => setDomainId(e.target.value)}
              placeholder="Leave blank to auto-derive DOM-<CODE>"
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 font-mono text-xs text-ink"
            />
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="block font-black text-ink">
              Name <span className="text-red-600">*</span>
            </label>
            <input
              type="text"
              value={name}
              disabled={isSubmitting}
              onChange={(e) => setName(e.target.value)}
              placeholder="e.g. Cloud Engineering"
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 font-bold text-ink"
            />
          </div>
          <div>
            <label className="block font-black text-ink">
              Code <span className="text-red-600">*</span>
            </label>
            <input
              type="text"
              value={code}
              disabled={isSubmitting}
              onChange={(e) => setCode(e.target.value)}
              placeholder="e.g. CLOUD"
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 font-mono font-bold text-ink uppercase"
            />
          </div>
        </div>

        <div>
          <label className="block font-black text-ink">Lifecycle Status</label>
          <select
            value={status}
            disabled={isSubmitting}
            onChange={(e) => setStatus(e.target.value as EntityStatus)}
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 font-bold text-ink"
          >
            {ENTITY_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block font-black text-ink">Description</label>
          <textarea
            rows={3}
            value={description}
            disabled={isSubmitting}
            onChange={(e) => setDescription(e.target.value)}
            placeholder="Scope of skills and roles grouped in this domain..."
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs text-ink"
          />
        </div>

        <div className="flex justify-end gap-2 border-t-2 border-ink/15 pt-3">
          <button
            type="button"
            disabled={isSubmitting}
            onClick={onClose}
            className="rounded-lg border-2 border-ink bg-white px-3.5 py-2 font-bold text-ink cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSubmitting}
            className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#D0FFA4] px-4 py-2 font-black text-ink shadow-[2px_2px_0px_#0d0d0d] cursor-pointer disabled:opacity-50"
          >
            {isSubmitting && <Loader2 className="size-3.5 animate-spin" />}
            {mode === "create" ? "Create Domain" : "Save Changes"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}

// --- Relationship Create / Edit Modal ---

export function RelationshipFormModal({
  mode,
  initialRelationship,
  initialSourceSkillId,
  initialSourceName,
  sources,
  onClose,
  onSuccess,
}: {
  mode: "create" | "edit";
  initialRelationship?: SkillRelationshipItem | null;
  initialSourceSkillId?: string;
  initialSourceName?: string;
  sources: KnowledgeSourceItem[];
  onClose: () => void;
  onSuccess: (rel: SkillRelationshipItem) => void;
}) {
  const [sourceSkillId, setSourceSkillId] = useState(
    initialRelationship?.source_skill_id ?? initialSourceSkillId ?? "",
  );
  const [targetSkillId, setTargetSkillId] = useState(initialRelationship?.target_skill_id ?? "");
  const [relationshipType, setRelationshipType] = useState<SkillRelationshipType>(
    initialRelationship?.relationship_type ?? "RELATED_TO",
  );
  const [verificationStatus, setVerificationStatus] = useState<"VERIFIED" | "UNVERIFIED">(
    initialRelationship?.verification_status === "UNVERIFIED" ? "UNVERIFIED" : "VERIFIED",
  );
  const [sourceId, setSourceId] = useState(initialRelationship?.source_id ?? "");
  const [evidenceNote, setEvidenceNote] = useState(initialRelationship?.evidence_note ?? "");
  const [evidenceDescription, setEvidenceDescription] = useState(
    initialRelationship?.evidence_description ?? "",
  );
  const [evidenceUrl, setEvidenceUrl] = useState(initialRelationship?.evidence_url ?? "");
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const typeInfo = RELATIONSHIP_TYPE_OPTIONS.find((t) => t.value === relationshipType);

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const validationErr = validateRelationshipFormInput({
      sourceSkillId,
      targetSkillId,
      relationshipType,
      evidenceUrl,
      isCreate: mode === "create",
    });
    if (validationErr) {
      setError(validationErr);
      return;
    }

    setIsSubmitting(true);
    setError(null);
    try {
      let saved: SkillRelationshipItem;
      if (mode === "create") {
        saved = await createSsksRelationship({
          source_skill_id: sourceSkillId.trim(),
          target_skill_id: targetSkillId.trim(),
          relationship_type: relationshipType,
          verification_status: verificationStatus,
          source_id: sourceId || undefined,
          evidence_note: evidenceNote.trim() || undefined,
          evidence_description: evidenceDescription.trim() || undefined,
          evidence_url: evidenceUrl.trim() || undefined,
        });
      } else {
        saved = await updateSsksRelationship(initialRelationship!.relationship_id, {
          relationship_type: relationshipType,
          verification_status: verificationStatus,
          source_id: sourceId || null,
          evidence_note: evidenceNote.trim() || null,
          evidence_description: evidenceDescription.trim() || null,
          evidence_url: evidenceUrl.trim() || null,
        });
      }
      onSuccess(saved);
    } catch (err) {
      setError(formatKnowledgeError(err, "Failed to save relationship.").message);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <ModalShell
      title={
        mode === "create"
          ? "Create Canonical Relationship"
          : `Edit Relationship ${initialRelationship?.relationship_id.slice(0, 8)}`
      }
      subtitle="Directed edge: Source Skill -> Relationship Type -> Target Skill. Duplicate edges and self-references are rejected."
      isSubmitting={isSubmitting}
      onClose={onClose}
    >
      <form onSubmit={handleSubmit} className="space-y-3 text-xs">
        {error && (
          <div className="rounded-lg border-2 border-ink bg-[#ffbaba] p-2.5 font-bold text-ink">
            {error}
          </div>
        )}

        {mode === "create" ? (
          <div className="grid grid-cols-1 gap-3">
            <AsyncSkillPicker
              label="Source Skill"
              value={sourceSkillId}
              selectedLabel={sourceSkillId === initialSourceSkillId ? initialSourceName : undefined}
              excludeSkillId={targetSkillId || undefined}
              required
              disabled={isSubmitting}
              onChange={(id) => {
                setSourceSkillId(id);
                setError(null);
              }}
            />
            <AsyncSkillPicker
              label="Target Skill"
              value={targetSkillId}
              excludeSkillId={sourceSkillId || undefined}
              required
              disabled={isSubmitting}
              onChange={(id) => {
                setTargetSkillId(id);
                setError(null);
              }}
            />
          </div>
        ) : (
          <div className="rounded-xl border-2 border-ink bg-white p-3 font-bold text-ink">
            Endpoints (immutable):{" "}
            <span className="font-mono">{sourceSkillId}</span> →{" "}
            <span className="font-mono">{targetSkillId}</span>
          </div>
        )}

        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
          <div>
            <label className="block font-black text-ink">
              Relationship Type <span className="text-red-600">*</span>
            </label>
            <select
              value={relationshipType}
              disabled={isSubmitting}
              onChange={(e) => setRelationshipType(e.target.value as SkillRelationshipType)}
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 font-bold text-ink"
            >
              {RELATIONSHIP_TYPE_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>
            {typeInfo && <p className="mt-1 text-[11px] text-muted">{typeInfo.directionHint}</p>}
          </div>

          <div>
            <label className="block font-black text-ink">Verification Status</label>
            <select
              value={verificationStatus}
              disabled={isSubmitting}
              onChange={(e) =>
                setVerificationStatus(e.target.value as "VERIFIED" | "UNVERIFIED")
              }
              className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 font-bold text-ink"
            >
              <option value="VERIFIED">VERIFIED</option>
              <option value="UNVERIFIED">UNVERIFIED</option>
            </select>
          </div>
        </div>

        <div>
          <label className="block font-black text-ink">Knowledge Source (optional)</label>
          <select
            value={sourceId}
            disabled={isSubmitting}
            onChange={(e) => setSourceId(e.target.value)}
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 font-medium text-ink"
          >
            <option value="">None</option>
            {sources.map((s) => (
              <option key={s.source_id} value={s.source_id}>
                {s.source_code} — {s.source_name}
              </option>
            ))}
          </select>
        </div>

        <div>
          <label className="block font-black text-ink">Evidence Note</label>
          <input
            type="text"
            value={evidenceNote}
            disabled={isSubmitting}
            onChange={(e) => setEvidenceNote(e.target.value)}
            placeholder="Short review rationale..."
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs text-ink"
          />
        </div>

        <div>
          <label className="block font-black text-ink">Evidence Description</label>
          <textarea
            rows={2}
            value={evidenceDescription}
            disabled={isSubmitting}
            onChange={(e) => setEvidenceDescription(e.target.value)}
            placeholder="Detailed semantic justification..."
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs text-ink"
          />
        </div>

        <div>
          <label className="block font-black text-ink">Evidence URL (HTTP/HTTPS)</label>
          <input
            type="url"
            value={evidenceUrl}
            disabled={isSubmitting}
            onChange={(e) => setEvidenceUrl(e.target.value)}
            placeholder="https://example.com/documentation"
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs text-ink"
          />
        </div>

        <div className="flex justify-end gap-2 border-t-2 border-ink/15 pt-3">
          <button
            type="button"
            disabled={isSubmitting}
            onClick={onClose}
            className="rounded-lg border-2 border-ink bg-white px-3.5 py-2 font-bold text-ink cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="submit"
            disabled={isSubmitting}
            className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#D0FFA4] px-4 py-2 font-black text-ink shadow-[2px_2px_0px_#0d0d0d] cursor-pointer disabled:opacity-50"
          >
            {isSubmitting && <Loader2 className="size-3.5 animate-spin" />}
            {mode === "create" ? "Create Relationship" : "Save Changes"}
          </button>
        </div>
      </form>
    </ModalShell>
  );
}
