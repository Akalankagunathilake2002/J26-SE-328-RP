"use client";

import { useEffect, useId, useState, type FormEvent } from "react";
import { ArrowRight, ExternalLink, Pencil, Trash2, X } from "lucide-react";

import {
  updateSsksRelationship,
  type KnowledgeSourceItem,
  type SkillRelationshipItem,
  type SkillRelationshipType,
} from "@/lib/ssksApi";
import { Button, ErrorState, StatusBadge } from "@/components/admin/ui";
import { MetadataFactsCard } from "./ReadOnlyMetadataSections";
import {
  SKILL_RELATIONSHIP_TYPE_OPTIONS,
  VERIFICATION_STATUS_OPTIONS,
  buildRelationshipUpdatePayload,
  extractSsksErrorMessage,
  formatRelationshipTypeLabel,
  formatTimestamp,
  validateRelationshipUpdateInput,
  type FieldErrors,
  type RelationshipFormValues,
} from "./knowledgeHelpers";

export interface RelationshipDetailDrawerProps {
  relationship: SkillRelationshipItem | null;
  initialEditMode?: boolean;
  skillNames: Record<string, string>;
  sources: KnowledgeSourceItem[];
  sourcesMap: Map<string, KnowledgeSourceItem>;
  onClose: () => void;
  onUpdated: (updated: SkillRelationshipItem) => void;
  onRequestDelete: (rel: SkillRelationshipItem) => void;
}

const INPUT_CLASS =
  "w-full rounded-[12px] border border-[#ddd7cb] bg-white px-3.5 py-2 text-sm text-[#1d1b24] outline-none transition-colors focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 disabled:bg-[#faf8f5] disabled:opacity-60";

export function RelationshipEditForm({
  relationship,
  sources,
  onCancel,
  onSaved,
}: {
  relationship: SkillRelationshipItem;
  sources: KnowledgeSourceItem[];
  onCancel: () => void;
  onSaved: (updated: SkillRelationshipItem, message: string) => void;
}) {
  const [values, setValues] = useState<Omit<RelationshipFormValues, "source_skill_id" | "target_skill_id">>({
    relationship_type: relationship.relationship_type,
    verification_status: relationship.verification_status,
    source_id: relationship.source_id ?? "",
    evidence_description: relationship.evidence_description ?? "",
    evidence_note: relationship.evidence_note ?? "",
    evidence_url: relationship.evidence_url ?? "",
  });
  const [fieldErrors, setFieldErrors] = useState<
    FieldErrors<"relationship_type" | "verification_status" | "evidence_url">
  >({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [infoNote, setInfoNote] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;
    setSubmitError(null);
    setInfoNote(null);

    const errors = validateRelationshipUpdateInput(values);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    const payload = buildRelationshipUpdatePayload(relationship, values);
    if (Object.keys(payload).length === 0) {
      setInfoNote("No changes detected. Modify a field before saving.");
      return;
    }

    setIsSubmitting(true);
    try {
      const updated = await updateSsksRelationship(relationship.relationship_id, payload);
      onSaved(updated, "Updated canonical skill relationship.");
    } catch (err) {
      setSubmitError(extractSsksErrorMessage(err, "Failed to update relationship."));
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
        <h3 className="text-sm font-semibold text-[#141413]">Edit Relationship</h3>
        <p className="mt-0.5 text-xs text-[#5a5663]">
          Source and target skills are immutable. Update relationship type, verification state, or evidence.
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

      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
        <div>
          <label htmlFor="rel-edit-type" className="block text-xs font-semibold text-[#1d1b24]">
            Relationship Type <span className="text-[#c4231b]">*</span>
          </label>
          <select
            id="rel-edit-type"
            value={values.relationship_type}
            disabled={isSubmitting}
            onChange={(e) =>
              setValues((prev) => ({
                ...prev,
                relationship_type: e.target.value as SkillRelationshipType,
              }))
            }
            className={`${INPUT_CLASS} mt-1.5`}
          >
            {SKILL_RELATIONSHIP_TYPE_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          {fieldErrors.relationship_type && (
            <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
              {fieldErrors.relationship_type}
            </p>
          )}
        </div>

        <div>
          <label htmlFor="rel-edit-status" className="block text-xs font-semibold text-[#1d1b24]">
            Verification Status <span className="text-[#c4231b]">*</span>
          </label>
          <select
            id="rel-edit-status"
            value={values.verification_status}
            disabled={isSubmitting}
            onChange={(e) =>
              setValues((prev) => ({ ...prev, verification_status: e.target.value }))
            }
            className={`${INPUT_CLASS} mt-1.5`}
          >
            {VERIFICATION_STATUS_OPTIONS.map((opt) => (
              <option key={opt.value} value={opt.value}>
                {opt.label}
              </option>
            ))}
          </select>
          {fieldErrors.verification_status && (
            <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
              {fieldErrors.verification_status}
            </p>
          )}
        </div>
      </div>

      <div>
        <label htmlFor="rel-edit-source" className="block text-xs font-semibold text-[#1d1b24]">
          Knowledge Source
        </label>
        <select
          id="rel-edit-source"
          value={values.source_id}
          disabled={isSubmitting}
          onChange={(e) => setValues((prev) => ({ ...prev, source_id: e.target.value }))}
          className={`${INPUT_CLASS} mt-1.5`}
        >
          <option value="">No source specified</option>
          {sources.map((src) => (
            <option key={src.source_id} value={src.source_id}>
              {src.source_name} ({src.source_code} v{src.source_version})
            </option>
          ))}
        </select>
      </div>

      <div>
        <label htmlFor="rel-edit-desc" className="block text-xs font-semibold text-[#1d1b24]">
          Evidence Description
        </label>
        <textarea
          id="rel-edit-desc"
          rows={3}
          value={values.evidence_description}
          disabled={isSubmitting}
          onChange={(e) =>
            setValues((prev) => ({ ...prev, evidence_description: e.target.value }))
          }
          className={`${INPUT_CLASS} mt-1.5`}
        />
      </div>

      <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
        <div>
          <label htmlFor="rel-edit-note" className="block text-xs font-semibold text-[#1d1b24]">
            Evidence Note
          </label>
          <input
            id="rel-edit-note"
            type="text"
            value={values.evidence_note}
            disabled={isSubmitting}
            onChange={(e) => setValues((prev) => ({ ...prev, evidence_note: e.target.value }))}
            className={`${INPUT_CLASS} mt-1.5`}
          />
        </div>
        <div>
          <label htmlFor="rel-edit-url" className="block text-xs font-semibold text-[#1d1b24]">
            Evidence URL
          </label>
          <input
            id="rel-edit-url"
            type="url"
            value={values.evidence_url}
            disabled={isSubmitting}
            onChange={(e) => {
              setValues((prev) => ({ ...prev, evidence_url: e.target.value }));
              if (fieldErrors.evidence_url) {
                setFieldErrors((prev) => ({ ...prev, evidence_url: undefined }));
              }
            }}
            placeholder="https://example.com/reference"
            className={`${INPUT_CLASS} mt-1.5`}
          />
          {fieldErrors.evidence_url && (
            <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
              {fieldErrors.evidence_url}
            </p>
          )}
        </div>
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

function RelationshipDetailDrawerInner({
  relationship,
  initialEditMode,
  skillNames,
  sources,
  sourcesMap,
  onClose,
  onUpdated,
  onRequestDelete,
}: {
  relationship: SkillRelationshipItem;
  initialEditMode: boolean;
  skillNames: Record<string, string>;
  sources: KnowledgeSourceItem[];
  sourcesMap: Map<string, KnowledgeSourceItem>;
  onClose: () => void;
  onUpdated: (updated: SkillRelationshipItem) => void;
  onRequestDelete: (rel: SkillRelationshipItem) => void;
}) {
  const titleId = useId();
  const [currentRel, setCurrentRel] = useState<SkillRelationshipItem>(relationship);
  const [isEditing, setIsEditing] = useState(initialEditMode);
  const [feedback, setFeedback] = useState<{ type: "success" | "error"; message: string } | null>(
    null,
  );

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") onClose();
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [onClose]);

  const sourceSkillName = skillNames[currentRel.source_skill_id] || currentRel.source_skill_id;
  const targetSkillName = skillNames[currentRel.target_skill_id] || currentRel.target_skill_id;
  const knowledgeSource = currentRel.source_id ? sourcesMap.get(currentRel.source_id) : undefined;

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#141413]/45 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onClick={(e) => {
        if (e.target === e.currentTarget) onClose();
      }}
    >
      <div className="flex h-full w-full max-w-2xl flex-col border-l border-[#e4dfd5] bg-[#faf8f5] shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-[#e4dfd5] bg-white px-5 py-4 sm:px-6">
          <div className="min-w-0 space-y-1.5">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge
                tone="violet"
                label={formatRelationshipTypeLabel(currentRel.relationship_type)}
              />
              <StatusBadge status={currentRel.verification_status} dot />
            </div>

            <h2
              id={titleId}
              className="flex flex-wrap items-center gap-2 font-editorial text-xl font-semibold leading-snug text-[#141413] sm:text-2xl"
            >
              <span>{sourceSkillName}</span>
              <ArrowRight className="size-4 shrink-0 text-[#8a877f]" aria-hidden="true" />
              <span>{targetSkillName}</span>
            </h2>
          </div>

          <button
            type="button"
            onClick={onClose}
            aria-label="Close detail drawer"
            className="grid size-9 shrink-0 place-items-center rounded-full text-[#6b6979] hover:bg-[#f4f2ee] hover:text-[#141413]"
          >
            <X className="size-4.5" aria-hidden="true" />
          </button>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 border-b border-[#efebe3] bg-[#faf8f5] px-5 py-3 sm:px-6">
          <span className="font-mono text-xs text-[#6b6979]">{currentRel.relationship_id}</span>
          <div className="flex flex-wrap items-center gap-2">
            <Button
              variant={isEditing ? "subtle" : "secondary"}
              size="sm"
              onClick={() => {
                setFeedback(null);
                setIsEditing((prev) => !prev);
              }}
              leftIcon={<Pencil className="size-3.5" aria-hidden="true" />}
            >
              {isEditing ? "View Details" : "Edit"}
            </Button>
            <Button
              variant="dangerOutline"
              size="sm"
              onClick={() => onRequestDelete(currentRel)}
              leftIcon={<Trash2 className="size-3.5" aria-hidden="true" />}
            >
              Delete
            </Button>
          </div>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-5 py-5 sm:px-6">
          {feedback && (
            <div
              role={feedback.type === "error" ? "alert" : "status"}
              className={`rounded-[14px] border px-4 py-3 text-sm font-medium ${
                feedback.type === "success"
                  ? "border-[#bfe8cb] bg-[#dcf5e3]/70 text-[#14592f]"
                  : "border-[#efc2c2] bg-[#fff5f5] text-[#842a2a]"
              }`}
            >
              {feedback.message}
            </div>
          )}

          {isEditing ? (
            <RelationshipEditForm
              key={`${currentRel.relationship_id}-${currentRel.updated_at}`}
              relationship={currentRel}
              sources={sources}
              onCancel={() => setIsEditing(false)}
              onSaved={(updated, message) => {
                setCurrentRel(updated);
                setIsEditing(false);
                setFeedback({ type: "success", message });
                onUpdated(updated);
              }}
            />
          ) : (
            <>
              <MetadataFactsCard
                title="Canonical Relationship Details"
                description={currentRel.evidence_description ?? currentRel.evidence_note}
                facts={[
                  { label: "Relationship ID", value: currentRel.relationship_id, mono: true },
                  {
                    label: "Relationship Type",
                    value: `${formatRelationshipTypeLabel(currentRel.relationship_type)} (${currentRel.relationship_type})`,
                  },
                  {
                    label: "Source Skill",
                    value: `${sourceSkillName} (${currentRel.source_skill_id})`,
                  },
                  {
                    label: "Target Skill",
                    value: `${targetSkillName} (${currentRel.target_skill_id})`,
                  },
                  {
                    label: "Verification Status",
                    value: <StatusBadge status={currentRel.verification_status} dot />,
                  },
                  {
                    label: "Knowledge Source",
                    value: knowledgeSource
                      ? `${knowledgeSource.source_name} (${knowledgeSource.source_code})`
                      : currentRel.source_id ?? "Not specified",
                  },
                  { label: "Evidence Note", value: currentRel.evidence_note || "—" },
                  {
                    label: "Evidence URL",
                    value: currentRel.evidence_url ? (
                      <a
                        href={currentRel.evidence_url}
                        target="_blank"
                        rel="noopener noreferrer"
                        className="inline-flex items-center gap-1 text-[#4a2fd0] underline underline-offset-2"
                      >
                        <span className="truncate">{currentRel.evidence_url}</span>
                        <ExternalLink className="size-3 shrink-0" aria-hidden="true" />
                      </a>
                    ) : (
                      "—"
                    ),
                  },
                  { label: "Reviewed By", value: currentRel.reviewed_by ?? "—", mono: true },
                  { label: "Last Updated", value: formatTimestamp(currentRel.updated_at) },
                ]}
              />
            </>
          )}
        </div>
      </div>
    </div>
  );
}

export function RelationshipDetailDrawer(props: RelationshipDetailDrawerProps) {
  if (!props.relationship) return null;
  return (
    <RelationshipDetailDrawerInner
      key={`${props.relationship.relationship_id}-${props.relationship.updated_at}-${props.initialEditMode ? "edit" : "view"}`}
      relationship={props.relationship}
      initialEditMode={Boolean(props.initialEditMode)}
      skillNames={props.skillNames}
      sources={props.sources}
      sourcesMap={props.sourcesMap}
      onClose={props.onClose}
      onUpdated={props.onUpdated}
      onRequestDelete={props.onRequestDelete}
    />
  );
}
