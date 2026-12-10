"use client";

import { useEffect, useState, type FormEvent } from "react";
import { ArrowRight, GitBranch, Layers } from "lucide-react";

import {
  fetchSsksRelationshipsForSkill,
  fetchSsksSkillAliases,
  fetchSsksSkillById,
  fetchSsksSkillDomains,
  fetchSsksSkillExternalIds,
  updateSsksSkill,
  type DomainItem,
  type KnowledgeSourceItem,
  type SkillAliasItem,
  type SkillExternalIdItem,
  type SkillItem,
  type SkillRelationshipItem,
} from "@/lib/ssksApi";
import { Button, EmptyState, ErrorState, LoadingState, StatusBadge } from "@/components/admin/ui";
import { EntityDetailDrawer } from "./EntityDetailDrawer";
import {
  AliasesReadOnlySection,
  ExternalIdsReadOnlySection,
  MetadataFactsCard,
} from "./ReadOnlyMetadataSections";
import {
  ENTITY_STATUS_OPTIONS,
  SKILL_NATURE_OPTIONS,
  SKILL_TYPE_OPTIONS,
  buildSkillUpdatePayload,
  extractSsksErrorMessage,
  formatRelationshipTypeLabel,
  formatSkillNature,
  formatSkillType,
  formatTimestamp,
  validateSkillEditInput,
  type FieldErrors,
  type SkillEditValues,
} from "./knowledgeHelpers";

export interface SkillDetailDrawerProps {
  skill: SkillItem | null;
  initialEditMode?: boolean;
  sourcesMap: Map<string, KnowledgeSourceItem>;
  onClose: () => void;
  onUpdated: (updated: SkillItem) => void;
  onRequestRetire: (skill: SkillItem) => void;
}

const INPUT_CLASS =
  "w-full rounded-[12px] border border-[#ddd7cb] bg-white px-3.5 py-2 text-sm text-[#1d1b24] outline-none transition-colors focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 disabled:bg-[#faf8f5] disabled:opacity-60";

export function SkillEditForm({
  skill,
  onCancel,
  onSaved,
}: {
  skill: SkillItem;
  onCancel: () => void;
  onSaved: (updated: SkillItem, message: string) => void;
}) {
  const [values, setValues] = useState<SkillEditValues>({
    preferred_name: skill.preferred_name,
    description: skill.description ?? "",
    skill_type: skill.skill_type,
    skill_nature: skill.skill_nature ?? "",
    status: skill.status,
  });
  const [fieldErrors, setFieldErrors] = useState<
    FieldErrors<"preferred_name" | "skill_type" | "skill_nature" | "status">
  >({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [infoNote, setInfoNote] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;

    setSubmitError(null);
    setInfoNote(null);

    const errors = validateSkillEditInput(values);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    const payload = buildSkillUpdatePayload(skill, values);
    if (Object.keys(payload).length === 0) {
      setInfoNote("No changes detected. Modify a field before saving.");
      return;
    }

    setIsSubmitting(true);
    try {
      const updated = await updateSsksSkill(skill.skill_id, payload);
      onSaved(updated, `Updated canonical skill "${updated.preferred_name}".`);
    } catch (err) {
      setSubmitError(extractSsksErrorMessage(err, "Failed to update skill."));
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <form
      onSubmit={(e) => {
        void handleSubmit(e);
      }}
      className="space-y-4 rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5"
      noValidate
    >
      <div>
        <h3 className="text-sm font-semibold text-[#141413]">Edit Skill Metadata</h3>
        <p className="mt-0.5 text-xs text-[#5a5663]">
          Canonical Skill ID is immutable. Changes persist directly to SSKS.
        </p>
      </div>

      {submitError && (
        <ErrorState variant="banner" title="Update failed" message={submitError} />
      )}

      {infoNote && (
        <div
          role="status"
          className="rounded-[12px] border border-[#ddd2ff] bg-[#f7f5ff] px-3.5 py-2.5 text-xs font-medium text-[#3d24b8]"
        >
          {infoNote}
        </div>
      )}

      <div>
        <label className="block text-xs font-semibold text-[#1d1b24]">
          Canonical Skill ID
        </label>
        <input
          type="text"
          value={skill.skill_id}
          disabled
          readOnly
          className={`${INPUT_CLASS} mt-1.5 font-mono text-xs`}
        />
      </div>

      <div>
        <label htmlFor="edit-skill-name" className="block text-xs font-semibold text-[#1d1b24]">
          Preferred Name <span className="text-[#c4231b]">*</span>
        </label>
        <input
          id="edit-skill-name"
          type="text"
          value={values.preferred_name}
          disabled={isSubmitting}
          maxLength={255}
          required
          onChange={(e) => {
            setValues((prev) => ({ ...prev, preferred_name: e.target.value }));
            if (fieldErrors.preferred_name) {
              setFieldErrors((prev) => ({ ...prev, preferred_name: undefined }));
            }
          }}
          className={`${INPUT_CLASS} mt-1.5`}
        />
        {fieldErrors.preferred_name && (
          <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
            {fieldErrors.preferred_name}
          </p>
        )}
      </div>

      <div>
        <label htmlFor="edit-skill-description" className="block text-xs font-semibold text-[#1d1b24]">
          Description
        </label>
        <textarea
          id="edit-skill-description"
          rows={3}
          value={values.description}
          disabled={isSubmitting}
          onChange={(e) => setValues((prev) => ({ ...prev, description: e.target.value }))}
          placeholder="Concise canonical skill description..."
          className={`${INPUT_CLASS} mt-1.5`}
        />
      </div>

      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
        <div>
          <label htmlFor="edit-skill-type" className="block text-xs font-semibold text-[#1d1b24]">
            Skill Type <span className="text-[#c4231b]">*</span>
          </label>
          <select
            id="edit-skill-type"
            value={values.skill_type}
            disabled={isSubmitting}
            onChange={(e) => setValues((prev) => ({ ...prev, skill_type: e.target.value }))}
            className={`${INPUT_CLASS} mt-1.5`}
          >
            {SKILL_TYPE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          {fieldErrors.skill_type && (
            <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
              {fieldErrors.skill_type}
            </p>
          )}
        </div>

        <div>
          <label htmlFor="edit-skill-nature" className="block text-xs font-semibold text-[#1d1b24]">
            Skill Nature
          </label>
          <select
            id="edit-skill-nature"
            value={values.skill_nature}
            disabled={isSubmitting}
            onChange={(e) => setValues((prev) => ({ ...prev, skill_nature: e.target.value }))}
            className={`${INPUT_CLASS} mt-1.5`}
          >
            <option value="">Unspecified</option>
            {SKILL_NATURE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          {fieldErrors.skill_nature && (
            <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
              {fieldErrors.skill_nature}
            </p>
          )}
        </div>
      </div>

      <div>
        <label htmlFor="edit-skill-status" className="block text-xs font-semibold text-[#1d1b24]">
          Status <span className="text-[#c4231b]">*</span>
        </label>
        <select
          id="edit-skill-status"
          value={values.status}
          disabled={isSubmitting}
          onChange={(e) => setValues((prev) => ({ ...prev, status: e.target.value }))}
          className={`${INPUT_CLASS} mt-1.5`}
        >
          {ENTITY_STATUS_OPTIONS.map((opt) => (
            <option key={opt.value} value={opt.value}>
              {opt.label}
            </option>
          ))}
        </select>
        {fieldErrors.status && (
          <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
            {fieldErrors.status}
          </p>
        )}
      </div>

      <div className="flex flex-wrap items-center justify-end gap-2.5 border-t border-[#efebe3] pt-4">
        <Button variant="secondary" size="md" onClick={onCancel} disabled={isSubmitting}>
          Cancel
        </Button>
        <Button type="submit" variant="primary" size="md" loading={isSubmitting}>
          {isSubmitting ? "Saving changes…" : "Save changes"}
        </Button>
      </div>
    </form>
  );
}

function SkillDetailDrawerInner({
  skill,
  initialEditMode,
  sourcesMap,
  onClose,
  onUpdated,
  onRequestRetire,
}: {
  skill: SkillItem;
  initialEditMode: boolean;
  sourcesMap: Map<string, KnowledgeSourceItem>;
  onClose: () => void;
  onUpdated: (updated: SkillItem) => void;
  onRequestRetire: (skill: SkillItem) => void;
}) {
  const [currentSkill, setCurrentSkill] = useState<SkillItem>(skill);
  const [isEditing, setIsEditing] = useState<boolean>(initialEditMode);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; message: string } | null>(
    null,
  );

  const [isLoadingMeta, setIsLoadingMeta] = useState(true);
  const [domains, setDomains] = useState<DomainItem[]>([]);
  const [domainsError, setDomainsError] = useState<string | null>(null);
  const [aliases, setAliases] = useState<SkillAliasItem[]>([]);
  const [aliasesError, setAliasesError] = useState<string | null>(null);
  const [externalIds, setExternalIds] = useState<SkillExternalIdItem[]>([]);
  const [externalIdsError, setExternalIdsError] = useState<string | null>(null);
  const [relationships, setRelationships] = useState<SkillRelationshipItem[]>([]);
  const [relationshipsError, setRelationshipsError] = useState<string | null>(null);
  const [relatedSkillNames, setRelatedSkillNames] = useState<Record<string, string>>({});

  useEffect(() => {
    let active = true;
    const skillId = skill.skill_id;

    const loadAll = async () => {
      await Promise.resolve();
      if (!active) return;

      setIsLoadingMeta(true);
      setDomainsError(null);
      setAliasesError(null);
      setExternalIdsError(null);
      setRelationshipsError(null);

      const [skillRes, domRes, aliasRes, extRes, relRes] = await Promise.allSettled([
        fetchSsksSkillById(skillId),
        fetchSsksSkillDomains(skillId),
        fetchSsksSkillAliases(skillId, { limit: 100 }),
        fetchSsksSkillExternalIds(skillId, { limit: 100 }),
        fetchSsksRelationshipsForSkill(skillId, 100),
      ]);

      if (!active) return;

      if (skillRes.status === "fulfilled") {
        setCurrentSkill(skillRes.value);
      }

      if (domRes.status === "fulfilled") {
        setDomains(domRes.value);
      } else {
        setDomainsError(extractSsksErrorMessage(domRes.reason, "Failed to load domains."));
      }

      if (aliasRes.status === "fulfilled") {
        setAliases(aliasRes.value);
      } else {
        setAliasesError(extractSsksErrorMessage(aliasRes.reason, "Failed to load aliases."));
      }

      if (extRes.status === "fulfilled") {
        setExternalIds(extRes.value);
      } else {
        setExternalIdsError(
          extractSsksErrorMessage(extRes.reason, "Failed to load external identifiers."),
        );
      }

      if (relRes.status === "fulfilled") {
        setRelationships(relRes.value);
        // Resolve preferred names only for skills directly linked to this skill.
        const counterpartIds = Array.from(
          new Set(
            relRes.value.flatMap((rel) =>
              [rel.source_skill_id, rel.target_skill_id].filter((id) => id !== skillId),
            ),
          ),
        ).slice(0, 30);

        if (counterpartIds.length > 0) {
          const nameResults = await Promise.allSettled(
            counterpartIds.map((id) => fetchSsksSkillById(id)),
          );
          if (active) {
            const nextNames: Record<string, string> = {};
            nameResults.forEach((res, idx) => {
              if (res.status === "fulfilled") {
                nextNames[counterpartIds[idx]] = res.value.preferred_name;
              }
            });
            setRelatedSkillNames(nextNames);
          }
        }
      } else {
        setRelationshipsError(
          extractSsksErrorMessage(relRes.reason, "Failed to load relationships."),
        );
      }

      if (active) {
        setIsLoadingMeta(false);
      }
    };

    void loadAll();
    return () => {
      active = false;
    };
  }, [skill.skill_id]);

  return (
    <EntityDetailDrawer
      open
      entityBadge="SKILL"
      canonicalId={currentSkill.skill_id}
      title={currentSkill.preferred_name}
      status={currentSkill.status}
      isEditing={isEditing}
      onToggleEdit={() => {
        setFeedback(null);
        setIsEditing((prev) => !prev);
      }}
      onRequestRetire={() => onRequestRetire(currentSkill)}
      onClose={onClose}
      feedback={feedback}
    >
      {isEditing ? (
        <SkillEditForm
          key={`${currentSkill.skill_id}-${currentSkill.updated_at}`}
          skill={currentSkill}
          onCancel={() => setIsEditing(false)}
          onSaved={(updated, message) => {
            setCurrentSkill(updated);
            setIsEditing(false);
            setFeedback({ type: "success", message });
            onUpdated(updated);
          }}
        />
      ) : (
        <>
          <MetadataFactsCard
            title="Canonical Skill Details"
            description={currentSkill.description}
            facts={[
              { label: "Skill ID", value: currentSkill.skill_id, mono: true },
              { label: "Status", value: <StatusBadge status={currentSkill.status} dot /> },
              { label: "Skill Type", value: formatSkillType(currentSkill.skill_type) },
              { label: "Skill Nature", value: formatSkillNature(currentSkill.skill_nature) },
              { label: "Created", value: formatTimestamp(currentSkill.created_at) },
              { label: "Last Updated", value: formatTimestamp(currentSkill.updated_at) },
            ]}
          />

          {/* Associated Domains (read-only) */}
          <section className="rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <Layers className="size-4 text-[#5b3df5]" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-[#141413]">Associated Domains</h3>
              </div>
              {!isLoadingMeta && !domainsError && (
                <span className="rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-0.5 text-xs font-semibold text-[#5a5663]">
                  {domains.length}
                </span>
              )}
            </div>

            <div className="mt-3">
              {isLoadingMeta ? (
                <LoadingState variant="inline" message="Loading associated domains…" />
              ) : domainsError ? (
                <ErrorState
                  variant="banner"
                  title="Could not load domains"
                  message={domainsError}
                />
              ) : domains.length === 0 ? (
                <EmptyState
                  compact
                  title="No domains associated"
                  description="Domain association management will be available in a later stage."
                  className="border-dashed bg-[#faf8f5]/60"
                />
              ) : (
                <ul className="flex flex-wrap gap-2">
                  {domains.map((dom) => (
                    <li
                      key={dom.domain_id}
                      className="inline-flex items-center gap-2 rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-3 py-1.5 text-xs font-semibold text-[#1d1b24]"
                    >
                      <span>{dom.name}</span>
                      <span className="font-mono text-[11px] text-[#6b6979]">{dom.code}</span>
                      <StatusBadge status={dom.status} />
                    </li>
                  ))}
                </ul>
              )}
            </div>
          </section>

          <AliasesReadOnlySection
            aliases={aliases}
            sourcesMap={sourcesMap}
            isLoading={isLoadingMeta}
            error={aliasesError}
          />

          <ExternalIdsReadOnlySection
            externalIds={externalIds}
            sourcesMap={sourcesMap}
            isLoading={isLoadingMeta}
            error={externalIdsError}
          />

          {/* Skill Relationships (read-only) */}
          <section className="rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5">
            <div className="flex items-center justify-between gap-2">
              <div className="flex items-center gap-2">
                <GitBranch className="size-4 text-[#5b3df5]" aria-hidden="true" />
                <h3 className="text-sm font-semibold text-[#141413]">Skill Relationships</h3>
              </div>
              {!isLoadingMeta && !relationshipsError && (
                <span className="rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-0.5 text-xs font-semibold text-[#5a5663]">
                  {relationships.length}
                </span>
              )}
            </div>

            <div className="mt-3">
              {isLoadingMeta ? (
                <LoadingState variant="inline" message="Loading skill relationships…" />
              ) : relationshipsError ? (
                <ErrorState
                  variant="banner"
                  title="Could not load relationships"
                  message={relationshipsError}
                />
              ) : relationships.length === 0 ? (
                <EmptyState
                  compact
                  title="No skill relationships linked"
                  description="Relationship creation and editing are managed in the Relationships workspace."
                  className="border-dashed bg-[#faf8f5]/60"
                />
              ) : (
                <ul className="divide-y divide-[#efebe3] rounded-[12px] border border-[#efebe3]">
                  {relationships.map((rel) => {
                    const sourceLabel =
                      rel.source_skill_id === currentSkill.skill_id
                        ? currentSkill.preferred_name
                        : relatedSkillNames[rel.source_skill_id] || rel.source_skill_id;
                    const targetLabel =
                      rel.target_skill_id === currentSkill.skill_id
                        ? currentSkill.preferred_name
                        : relatedSkillNames[rel.target_skill_id] || rel.target_skill_id;

                    return (
                      <li
                        key={rel.relationship_id}
                        className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-xs"
                      >
                        <div className="flex min-w-0 flex-wrap items-center gap-1.5 text-sm font-semibold text-[#1d1b24]">
                          <span className="truncate">{sourceLabel}</span>
                          <ArrowRight className="size-3.5 shrink-0 text-[#8a877f]" aria-hidden="true" />
                          <span className="rounded-full bg-[#efe8ff] px-2 py-0.5 text-[11px] font-semibold text-[#3d24b8]">
                            {formatRelationshipTypeLabel(rel.relationship_type)}
                          </span>
                          <ArrowRight className="size-3.5 shrink-0 text-[#8a877f]" aria-hidden="true" />
                          <span className="truncate">{targetLabel}</span>
                        </div>
                        <StatusBadge status={rel.verification_status} />
                      </li>
                    );
                  })}
                </ul>
              )}
            </div>
          </section>
        </>
      )}
    </EntityDetailDrawer>
  );
}

export function SkillDetailDrawer({
  skill,
  initialEditMode = false,
  sourcesMap,
  onClose,
  onUpdated,
  onRequestRetire,
}: SkillDetailDrawerProps) {
  if (!skill) return null;

  return (
    <SkillDetailDrawerInner
      key={`${skill.skill_id}-${skill.updated_at}-${initialEditMode ? "edit" : "view"}`}
      skill={skill}
      initialEditMode={initialEditMode}
      sourcesMap={sourcesMap}
      onClose={onClose}
      onUpdated={onUpdated}
      onRequestRetire={onRequestRetire}
    />
  );
}
