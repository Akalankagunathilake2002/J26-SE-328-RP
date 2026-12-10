"use client";

import { useEffect, useId, useState, type FormEvent } from "react";
import { X } from "lucide-react";

import {
  createSsksRelationship,
  type KnowledgeSourceItem,
  type SkillItem,
  type SkillRelationshipItem,
  type SkillRelationshipType,
} from "@/lib/ssksApi";
import { Button, ErrorState } from "@/components/admin/ui";
import { AsyncSkillCombobox } from "./AsyncSkillCombobox";
import {
  SKILL_RELATIONSHIP_TYPE_OPTIONS,
  VERIFICATION_STATUS_OPTIONS,
  extractSsksErrorMessage,
  validateRelationshipCreateInput,
  type FieldErrors,
  type RelationshipFormValues,
} from "./knowledgeHelpers";

export interface RelationshipFormModalProps {
  open: boolean;
  sources: KnowledgeSourceItem[];
  onClose: () => void;
  onCreated: (
    created: SkillRelationshipItem,
    resolvedNames: Record<string, string>,
  ) => void;
}

const INPUT_CLASS =
  "w-full rounded-[12px] border border-[#ddd7cb] bg-white px-3.5 py-2 text-sm text-[#1d1b24] outline-none transition-colors focus:border-[#5b3df5] focus:ring-4 focus:ring-[#5b3df5]/15 disabled:bg-[#faf8f5] disabled:opacity-60";

function RelationshipFormModalInner({
  sources,
  onClose,
  onCreated,
}: Omit<RelationshipFormModalProps, "open">) {
  const titleId = useId();
  const [values, setValues] = useState<RelationshipFormValues>({
    source_skill_id: "",
    target_skill_id: "",
    relationship_type: "RELATED_TO",
    verification_status: "VERIFIED",
    source_id: "",
    evidence_description: "",
    evidence_note: "",
    evidence_url: "",
  });
  const [sourceLabel, setSourceLabel] = useState("");
  const [targetLabel, setTargetLabel] = useState("");
  const [fieldErrors, setFieldErrors] = useState<
    FieldErrors<
      "source_skill_id" | "target_skill_id" | "relationship_type" | "verification_status" | "evidence_url"
    >
  >({});
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [isSubmitting, setIsSubmitting] = useState(false);

  useEffect(() => {
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape" && !isSubmitting) {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [isSubmitting, onClose]);

  const handleSubmit = async (event: FormEvent) => {
    event.preventDefault();
    if (isSubmitting) return;
    setSubmitError(null);

    const errors = validateRelationshipCreateInput(values);
    setFieldErrors(errors);
    if (Object.keys(errors).length > 0) return;

    setIsSubmitting(true);
    try {
      const created = await createSsksRelationship({
        source_skill_id: values.source_skill_id.trim(),
        target_skill_id: values.target_skill_id.trim(),
        relationship_type: values.relationship_type as SkillRelationshipType,
        verification_status: values.verification_status,
        source_id: values.source_id.trim() || undefined,
        evidence_description: values.evidence_description.trim() || undefined,
        evidence_note: values.evidence_note.trim() || undefined,
        evidence_url: values.evidence_url.trim() || undefined,
      });

      const resolved: Record<string, string> = {};
      if (sourceLabel) resolved[created.source_skill_id] = sourceLabel;
      if (targetLabel) resolved[created.target_skill_id] = targetLabel;
      onCreated(created, resolved);
    } catch (err) {
      setSubmitError(extractSsksErrorMessage(err, "Failed to create skill relationship."));
    } finally {
      setIsSubmitting(false);
    }
  };

  const handlePickSource = (skill: SkillItem | null) => {
    setValues((prev) => ({ ...prev, source_skill_id: skill?.skill_id ?? "" }));
    setSourceLabel(skill?.preferred_name ?? "");
    if (fieldErrors.source_skill_id || fieldErrors.target_skill_id) {
      setFieldErrors((prev) => ({
        ...prev,
        source_skill_id: undefined,
        target_skill_id: undefined,
      }));
    }
  };

  const handlePickTarget = (skill: SkillItem | null) => {
    setValues((prev) => ({ ...prev, target_skill_id: skill?.skill_id ?? "" }));
    setTargetLabel(skill?.preferred_name ?? "");
    if (fieldErrors.target_skill_id) {
      setFieldErrors((prev) => ({ ...prev, target_skill_id: undefined }));
    }
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-[#141413]/45 p-4 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby={titleId}
      onClick={(e) => {
        if (e.target === e.currentTarget && !isSubmitting) {
          onClose();
        }
      }}
    >
      <div className="max-h-[92vh] w-full max-w-xl overflow-y-auto rounded-[20px] border border-[#e4dfd5] bg-white shadow-[0_24px_54px_-24px_rgba(20,20,19,0.45)]">
        <div className="flex items-start justify-between gap-3 border-b border-[#efebe3] px-6 py-4">
          <div>
            <h2 id={titleId} className="font-editorial text-xl font-semibold text-[#141413]">
              Create Skill Relationship
            </h2>
            <p className="mt-0.5 text-xs text-[#5a5663]">
              Link two distinct canonical skills using an SSKS ontology relationship type.
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={isSubmitting}
            aria-label="Close modal"
            className="grid size-8 place-items-center rounded-full text-[#6b6979] hover:bg-[#f4f2ee] hover:text-[#141413] disabled:opacity-45"
          >
            <X className="size-4" aria-hidden="true" />
          </button>
        </div>

        <form
          onSubmit={(e) => {
            void handleSubmit(e);
          }}
          className="space-y-4 p-6"
          noValidate
        >
          {submitError && (
            <ErrorState variant="banner" title="Creation failed" message={submitError} />
          )}

          <div>
            <label className="block text-xs font-semibold text-[#1d1b24]">
              Source Skill <span className="text-[#c4231b]">*</span>
            </label>
            <AsyncSkillCombobox
              value={values.source_skill_id}
              selectedLabel={sourceLabel}
              excludeSkillId={values.target_skill_id || undefined}
              onChange={handlePickSource}
              placeholder="Search and select source skill…"
              ariaLabel="Select source skill"
              disabled={isSubmitting}
              className="mt-1.5"
            />
            {fieldErrors.source_skill_id && (
              <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
                {fieldErrors.source_skill_id}
              </p>
            )}
          </div>

          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <div>
              <label htmlFor="rel-create-type" className="block text-xs font-semibold text-[#1d1b24]">
                Relationship Type <span className="text-[#c4231b]">*</span>
              </label>
              <select
                id="rel-create-type"
                value={values.relationship_type}
                disabled={isSubmitting}
                onChange={(e) =>
                  setValues((prev) => ({ ...prev, relationship_type: e.target.value }))
                }
                className={`${INPUT_CLASS} mt-1.5`}
              >
                {SKILL_RELATIONSHIP_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label} ({opt.value})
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
              <label htmlFor="rel-create-status" className="block text-xs font-semibold text-[#1d1b24]">
                Verification Status <span className="text-[#c4231b]">*</span>
              </label>
              <select
                id="rel-create-status"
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
            <label className="block text-xs font-semibold text-[#1d1b24]">
              Target Skill <span className="text-[#c4231b]">*</span>
            </label>
            <AsyncSkillCombobox
              value={values.target_skill_id}
              selectedLabel={targetLabel}
              excludeSkillId={values.source_skill_id || undefined}
              onChange={handlePickTarget}
              placeholder="Search and select target skill…"
              ariaLabel="Select target skill"
              disabled={isSubmitting}
              className="mt-1.5"
            />
            {fieldErrors.target_skill_id && (
              <p role="alert" className="mt-1 text-xs font-medium text-[#c4231b]">
                {fieldErrors.target_skill_id}
              </p>
            )}
          </div>

          <div>
            <label htmlFor="rel-create-source" className="block text-xs font-semibold text-[#1d1b24]">
              Knowledge Source (Optional)
            </label>
            <select
              id="rel-create-source"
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
            <label htmlFor="rel-create-desc" className="block text-xs font-semibold text-[#1d1b24]">
              Evidence Description
            </label>
            <textarea
              id="rel-create-desc"
              rows={2}
              value={values.evidence_description}
              disabled={isSubmitting}
              onChange={(e) =>
                setValues((prev) => ({ ...prev, evidence_description: e.target.value }))
              }
              placeholder="Justification or provenance summary…"
              className={`${INPUT_CLASS} mt-1.5`}
            />
          </div>

          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <div>
              <label htmlFor="rel-create-note" className="block text-xs font-semibold text-[#1d1b24]">
                Evidence Note
              </label>
              <input
                id="rel-create-note"
                type="text"
                value={values.evidence_note}
                disabled={isSubmitting}
                onChange={(e) =>
                  setValues((prev) => ({ ...prev, evidence_note: e.target.value }))
                }
                placeholder="Concise reviewer note"
                className={`${INPUT_CLASS} mt-1.5`}
              />
            </div>

            <div>
              <label htmlFor="rel-create-url" className="block text-xs font-semibold text-[#1d1b24]">
                Evidence URL
              </label>
              <input
                id="rel-create-url"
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
            <Button variant="secondary" size="md" onClick={onClose} disabled={isSubmitting}>
              Cancel
            </Button>
            <Button type="submit" variant="primary" size="md" loading={isSubmitting}>
              {isSubmitting ? "Creating…" : "Create Relationship"}
            </Button>
          </div>
        </form>
      </div>
    </div>
  );
}

export function RelationshipFormModal({
  open,
  sources,
  onClose,
  onCreated,
}: RelationshipFormModalProps) {
  if (!open) return null;
  return (
    <RelationshipFormModalInner
      sources={sources}
      onClose={onClose}
      onCreated={onCreated}
    />
  );
}
