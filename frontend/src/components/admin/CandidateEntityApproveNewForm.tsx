"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  Plus,
  Trash2,
} from "lucide-react";

import { Button, StatusBadge } from "@/components/admin/ui";

import {
  reviewCandidateEntity,
  type CandidateEntityItem,
  type CandidateReviewAliasItem,
  type CandidateReviewExternalIdItem,
  type DomainItem,
  type KnowledgeSourceItem,
} from "@/lib/ssksApi";
import {
  SKILL_NATURE_OPTIONS,
  SKILL_TYPE_OPTIONS,
  buildApproveNewPayload,
  formatSsksReviewError,
  normalizeConceptNameClient,
  validateApproveNewForm,
} from "./candidateEntityHelpers";

export interface CandidateEntityApproveNewFormProps {
  candidate: CandidateEntityItem;
  domains: DomainItem[];
  sources: KnowledgeSourceItem[];
  initialDomainIds?: string[];
  initialReviewNote?: string;
  onCancel: () => void;
  onSuccess: (updated: CandidateEntityItem) => void;
}

export function CandidateEntityApproveNewForm({
  candidate,
  domains,
  sources,
  initialDomainIds,
  initialReviewNote = "",
  onCancel,
  onSuccess,
}: CandidateEntityApproveNewFormProps) {
  const activeDomains = domains.filter((d) => d.status === "ACTIVE");
  const activeDomainSet = new Set(activeDomains.map((d) => d.domain_id));
  const mergedProposed = [
    ...(candidate.proposed_domain_ids || []),
    ...(initialDomainIds || []),
  ];
  const initialProposedDomains = Array.from(new Set(mergedProposed)).filter((id) =>
    activeDomainSet.has(id),
  );
  const initialDomainsForType =
    candidate.entity_type === "ROLE"
      ? initialProposedDomains.slice(0, 1)
      : initialProposedDomains;

  const [preferredName, setPreferredName] = useState(candidate.submitted_name);
  const [description, setDescription] = useState(candidate.description || "");
  const [skillType, setSkillType] = useState(candidate.proposed_skill_type || "");
  const [skillNature, setSkillNature] = useState(candidate.proposed_skill_nature || "");
  const [selectedDomains, setSelectedDomains] = useState<string[]>(initialDomainsForType);
  const [addSubmittedAsAlias, setAddSubmittedAsAlias] = useState(false);
  const [aliases, setAliases] = useState<CandidateReviewAliasItem[]>([]);
  const [externalIds, setExternalIds] = useState<CandidateReviewExternalIdItem[]>([]);
  const [reviewNote, setReviewNote] = useState(initialReviewNote);
  const [confirming, setConfirming] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    guidance?: string;
    requiresRelogin?: boolean;
  } | null>(null);

  const preferredDiffersFromSubmitted =
    normalizeConceptNameClient(preferredName) !== normalizeConceptNameClient(candidate.submitted_name);

  const toggleDomain = (domainId: string) => {
    setErrorInfo(null);
    setConfirming(false);
    setSelectedDomains((prev) => {
      if (candidate.entity_type === "ROLE") {
        return prev.includes(domainId) ? [] : [domainId];
      }
      return prev.includes(domainId) ? prev.filter((id) => id !== domainId) : [...prev, domainId];
    });
  };

  const handleReviewBeforeSubmit = () => {
    const input = {
      entityType: candidate.entity_type,
      submittedName: candidate.submitted_name,
      preferredName,
      description,
      skillType,
      skillNature,
      domainIds: selectedDomains,
      addSubmittedNameAsAlias: addSubmittedAsAlias,
      aliases,
      externalIds,
      reviewNote,
    };
    const err = validateApproveNewForm(input);
    if (err) {
      setErrorInfo({ title: "Validation Error", message: err });
      return;
    }
    setErrorInfo(null);
    setConfirming(true);
  };

  const handleConfirmSubmit = async () => {
    const input = {
      entityType: candidate.entity_type,
      submittedName: candidate.submitted_name,
      preferredName,
      description,
      skillType,
      skillNature,
      domainIds: selectedDomains,
      addSubmittedNameAsAlias: addSubmittedAsAlias,
      aliases,
      externalIds,
      reviewNote,
    };
    const err = validateApproveNewForm(input);
    if (err) {
      setErrorInfo({ title: "Validation Error", message: err });
      setConfirming(false);
      return;
    }

    setIsSubmitting(true);
    setErrorInfo(null);
    try {
      const payload = buildApproveNewPayload(input);
      const updated = await reviewCandidateEntity(candidate.candidate_entity_id, payload);
      onSuccess(updated);
    } catch (caught) {
      const formatted = formatSsksReviewError(caught);
      setErrorInfo({
        title: formatted.title,
        message: formatted.message,
        guidance: formatted.guidance,
        requiresRelogin: formatted.requiresRelogin,
      });
      setConfirming(false);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-4 rounded-xl border border-[#cce4d8] bg-[#f8fcfa] p-4 shadow-xs">
      <div className="flex items-start justify-between gap-2 border-b border-[#deece4] pb-3">
        <div className="space-y-1">
          <StatusBadge tone="success" label={`New Canonical ${candidate.entity_type}`} />
          <h4 className="pt-1 font-editorial text-base font-semibold text-[#141413]">
            Approve as New Canonical Entity
          </h4>
          <p className="text-xs text-[#6b6979]">
            Creates a new active {candidate.entity_type === "SKILL" ? "SK-*" : "RL-*"} canonical concept. Aliases are only created if explicitly added below.
          </p>
        </div>
        <button
          type="button"
          onClick={onCancel}
          disabled={isSubmitting}
          className="text-xs font-medium text-[#6b6979] hover:text-[#141413] underline cursor-pointer disabled:opacity-50"
        >
          Back
        </button>
      </div>

      {errorInfo && (
        <div className="rounded-lg border border-[#f3c5ca] bg-[#fff5f6] p-3 text-xs text-[#8f2631]">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 size-4 shrink-0" />
            <div className="space-y-1">
              <p className="font-semibold">{errorInfo.title}</p>
              <p>{errorInfo.message}</p>
              {errorInfo.guidance && <p className="text-[11px] text-[#6d1f29]">{errorInfo.guidance}</p>}
              {errorInfo.requiresRelogin && (
                <Link
                  href="/login?next=/admin/candidates/entities"
                  className="inline-block font-semibold underline"
                >
                  Sign in again
                </Link>
              )}
            </div>
          </div>
        </div>
      )}

      {/* Common Fields */}
      <div className="space-y-3">
        <div>
          <label className="block text-xs font-semibold text-[#141413]">
            Preferred Canonical Name <span className="text-[#c82d3d]">*</span>
          </label>
          <input
            type="text"
            value={preferredName}
            disabled={isSubmitting}
            onChange={(e) => {
              setPreferredName(e.target.value);
              setErrorInfo(null);
              setConfirming(false);
            }}
            placeholder="Canonical preferred name"
            className="mt-1.5 w-full rounded-lg border border-[#d8d3c8] bg-white px-3 py-2 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
          />
          <p className="mt-1 text-[11px] text-[#6b6979]">
            Original submitted name stays preserved as &ldquo;{candidate.submitted_name}&rdquo;.
          </p>
        </div>

        <div>
          <label className="block text-xs font-semibold text-[#141413]">Description</label>
          <textarea
            rows={2}
            value={description}
            disabled={isSubmitting}
            onChange={(e) => {
              setDescription(e.target.value);
              setConfirming(false);
            }}
            placeholder="Concise definition for taxonomy consumers..."
            className="mt-1.5 w-full rounded-lg border border-[#d8d3c8] bg-white px-3 py-2 text-xs text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
          />
        </div>

        {/* SKILL-Only Fields (hidden for ROLE) */}
        {candidate.entity_type === "SKILL" && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-semibold text-[#141413]">
                Skill Type <span className="text-[#c82d3d]">*</span>
              </label>
              <select
                value={skillType}
                disabled={isSubmitting}
                onChange={(e) => {
                  setSkillType(e.target.value);
                  setErrorInfo(null);
                  setConfirming(false);
                }}
                className="mt-1.5 w-full rounded-lg border border-[#d8d3c8] bg-white px-2.5 py-2 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15 cursor-pointer"
              >
                <option value="">Select skill type...</option>
                {SKILL_TYPE_OPTIONS.map((opt) => (
                  <option key={opt.value} value={opt.value}>
                    {opt.label}
                  </option>
                ))}
              </select>
            </div>

            <div>
              <label className="block text-xs font-semibold text-[#141413]">Skill Nature</label>
              <select
                value={skillNature}
                disabled={isSubmitting}
                onChange={(e) => {
                  setSkillNature(e.target.value);
                  setConfirming(false);
                }}
                className="mt-1.5 w-full rounded-lg border border-[#d8d3c8] bg-white px-2.5 py-2 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15 cursor-pointer"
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
        )}

        {/* Active Domain Association Controls */}
        <div>
          <label className="block text-xs font-semibold text-[#141413]">
            {candidate.entity_type === "ROLE"
              ? `Canonical Domain (${selectedDomains[0] ? selectedDomains[0] : "None"})`
              : `Active Domains (${selectedDomains.length} selected)`}
          </label>
          <p className="text-[11px] text-[#6b6979]">
            {candidate.entity_type === "ROLE"
              ? "A canonical role may belong to at most one ACTIVE domain (optional)."
              : "Only existing ACTIVE taxonomy domains can be associated."}
          </p>
          {activeDomains.length === 0 ? (
            <p className="mt-1 text-xs italic text-[#6b6979]">No active domains loaded.</p>
          ) : candidate.entity_type === "ROLE" ? (
            <select
              value={selectedDomains[0] || ""}
              disabled={isSubmitting}
              onChange={(e) => {
                const val = e.target.value;
                setErrorInfo(null);
                setConfirming(false);
                setSelectedDomains(val ? [val] : []);
              }}
              className="mt-1.5 w-full rounded-lg border border-[#d8d3c8] bg-white px-2.5 py-2 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15 cursor-pointer"
            >
              <option value="">No domain (unassigned)</option>
              {activeDomains.map((dom) => (
                <option key={dom.domain_id} value={dom.domain_id}>
                  {dom.name} ({dom.domain_id})
                </option>
              ))}
            </select>
          ) : (
            <div className="mt-1.5 flex flex-wrap gap-1.5">
              {activeDomains.map((dom) => {
                const isSelected = selectedDomains.includes(dom.domain_id);
                return (
                  <button
                    key={dom.domain_id}
                    type="button"
                    disabled={isSubmitting}
                    onClick={() => toggleDomain(dom.domain_id)}
                    className={`rounded-lg border px-2.5 py-1 text-[11px] font-medium transition-colors cursor-pointer ${
                      isSelected
                        ? "border-[#5b3df5] bg-[#f4f1ff] text-[#4527d4] font-semibold"
                        : "border-[#d8d3c8] bg-white text-[#5a5663] hover:border-[#b7b0a2] hover:text-[#141413]"
                    }`}
                  >
                    {dom.name} ({dom.domain_id})
                  </button>
                );
              })}
            </div>
          )}
        </div>

        {/* Explicit Alias Controls */}
        <div className="space-y-2 rounded-lg border border-[#e4dfd5] bg-white p-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-xs font-semibold text-[#141413]">Explicit Alias Creation</p>
              <p className="text-[11px] text-[#6b6979]">
                A canonical name identifies the primary concept; aliases are exact alternative names approved for matching.
              </p>
            </div>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={isSubmitting}
              onClick={() => {
                setAliases((prev) => [
                  ...prev,
                  { alias_text: "", verification_status: "VERIFIED", source_id: null },
                ]);
                setErrorInfo(null);
                setConfirming(false);
              }}
            >
              <Plus className="size-3" aria-hidden="true" />
              Add Alias
            </Button>
          </div>

          {preferredDiffersFromSubmitted && (
            <label className="flex items-start gap-2 rounded-md border border-[#e4dfd5] bg-[#faf8f5] p-2.5 text-xs cursor-pointer">
              <input
                type="checkbox"
                checked={addSubmittedAsAlias}
                disabled={isSubmitting}
                onChange={(e) => {
                  setAddSubmittedAsAlias(e.target.checked);
                  setConfirming(false);
                }}
                className="mt-0.5 size-4 accent-[#5b3df5]"
              />
              <span>
                <strong className="font-semibold text-[#141413]">
                  Approve original submitted name (&ldquo;{candidate.submitted_name}&rdquo;) as a verified alias
                </strong>
                <span className="block text-[11px] text-[#6b6979]">
                  Opt-in only: leave unchecked unless the original phrase is a true synonym of &ldquo;{preferredName.trim()}&rdquo;.
                </span>
              </span>
            </label>
          )}

          {aliases.map((item, idx) => (
            <div key={idx} className="grid grid-cols-1 gap-2 sm:grid-cols-12 items-center">
              <input
                type="text"
                value={item.alias_text}
                disabled={isSubmitting}
                onChange={(e) => {
                  const next = [...aliases];
                  next[idx] = { ...next[idx], alias_text: e.target.value };
                  setAliases(next);
                  setErrorInfo(null);
                  setConfirming(false);
                }}
                placeholder="Explicit synonym / alias..."
                className="sm:col-span-6 rounded-lg border border-[#d8d3c8] bg-white px-2.5 py-1.5 text-xs text-[#141413] focus:border-[#5b3df5] focus:outline-none"
              />
              <select
                value={item.verification_status ?? "VERIFIED"}
                disabled={isSubmitting}
                onChange={(e) => {
                  const next = [...aliases];
                  next[idx] = {
                    ...next[idx],
                    verification_status: e.target.value as "VERIFIED" | "UNVERIFIED",
                  };
                  setAliases(next);
                  setConfirming(false);
                }}
                className="sm:col-span-4 rounded-lg border border-[#d8d3c8] bg-white px-2 py-1.5 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none"
              >
                <option value="VERIFIED">VERIFIED</option>
                <option value="UNVERIFIED">UNVERIFIED</option>
              </select>
              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => {
                  setAliases((prev) => prev.filter((_, i) => i !== idx));
                  setConfirming(false);
                }}
                className="sm:col-span-2 inline-flex items-center justify-center rounded-lg border border-[#f3c5ca] bg-[#fff5f6] px-2 py-1.5 text-xs font-medium text-[#b42336] hover:bg-[#feeaec] cursor-pointer"
                aria-label="Remove alias row"
              >
                <Trash2 className="size-3.5" />
              </button>
            </div>
          ))}
        </div>

        {/* Optional External Identifiers */}
        {sources.length > 0 && (
          <div className="space-y-2 rounded-lg border border-[#e4dfd5] bg-white p-3">
            <div className="flex items-center justify-between gap-2">
              <div>
                <p className="text-xs font-semibold text-[#141413]">External Identifiers (Optional)</p>
                <p className="text-[11px] text-[#6b6979]">
                  Attach reference identifiers from registered taxonomy sources (e.g. ESCO URI, O*NET code).
                </p>
              </div>
              <Button
                type="button"
                variant="secondary"
                size="sm"
                disabled={isSubmitting}
                onClick={() => {
                  setExternalIds((prev) => [
                    ...prev,
                    { source_id: sources[0]?.source_id || "", external_identifier: "" },
                  ]);
                  setConfirming(false);
                }}
              >
                <Plus className="size-3" aria-hidden="true" />
                Add External ID
              </Button>
            </div>

            {externalIds.map((ext, idx) => (
              <div key={idx} className="grid grid-cols-1 gap-2 sm:grid-cols-12 items-center">
                <select
                  value={ext.source_id}
                  disabled={isSubmitting}
                  onChange={(e) => {
                    const next = [...externalIds];
                    next[idx] = { ...next[idx], source_id: e.target.value };
                    setExternalIds(next);
                    setConfirming(false);
                  }}
                  className="sm:col-span-5 rounded-lg border border-[#d8d3c8] bg-white px-2 py-1.5 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none"
                >
                  {sources.map((src) => (
                    <option key={src.source_id} value={src.source_id}>
                      {src.source_code} ({src.source_name})
                    </option>
                  ))}
                </select>
                <input
                  type="text"
                  value={ext.external_identifier}
                  disabled={isSubmitting}
                  onChange={(e) => {
                    const next = [...externalIds];
                    next[idx] = { ...next[idx], external_identifier: e.target.value };
                    setExternalIds(next);
                    setErrorInfo(null);
                    setConfirming(false);
                  }}
                  placeholder="External ID / URI..."
                  className="sm:col-span-5 rounded-lg border border-[#d8d3c8] bg-white px-2.5 py-1.5 text-xs text-[#141413] focus:border-[#5b3df5] focus:outline-none"
                />
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={() => {
                    setExternalIds((prev) => prev.filter((_, i) => i !== idx));
                    setConfirming(false);
                  }}
                  className="sm:col-span-2 inline-flex items-center justify-center rounded-lg border border-[#f3c5ca] bg-[#fff5f6] px-2 py-1.5 text-xs font-medium text-[#b42336] hover:bg-[#feeaec] cursor-pointer"
                  aria-label="Remove external ID row"
                >
                  <Trash2 className="size-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}

        <div>
          <label className="block text-xs font-semibold text-[#141413]">Review Note (Optional)</label>
          <textarea
            rows={2}
            value={reviewNote}
            disabled={isSubmitting}
            onChange={(e) => {
              setReviewNote(e.target.value);
              setConfirming(false);
            }}
            placeholder="Optional audit note explaining approval..."
            className="mt-1.5 w-full rounded-lg border border-[#d8d3c8] bg-white px-3 py-2 text-xs text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
          />
        </div>
      </div>

      {/* Confirmation Summary Box */}
      {confirming ? (
        <div className="rounded-xl border border-[#e2d4b7] bg-[#fffbf2] p-3.5 space-y-2 text-xs">
          <p className="font-semibold text-[#141413] uppercase tracking-wider text-[11px]">
            Confirm New Canonical Creation
          </p>
          <ul className="space-y-1 text-[#4a4752]">
            <li>
              <strong className="text-[#141413]">Entity Type:</strong> {candidate.entity_type}
            </li>
            <li>
              <strong className="text-[#141413]">Preferred Canonical Name:</strong> {preferredName.trim()}
            </li>
            {candidate.entity_type === "SKILL" && (
              <li>
                <strong className="text-[#141413]">Classification:</strong> {skillType}
                {skillNature ? ` / ${skillNature}` : ""}
              </li>
            )}
            <li>
              <strong className="text-[#141413]">Domains:</strong>{" "}
              {selectedDomains.length > 0 ? selectedDomains.join(", ") : "None"}
            </li>
            <li>
              <strong className="text-[#141413]">Explicit Aliases:</strong>{" "}
              {(() => {
                const list = [
                  ...(addSubmittedAsAlias && preferredDiffersFromSubmitted
                    ? [`${candidate.submitted_name} (VERIFIED)`]
                    : []),
                  ...aliases.map(
                    (a) => `${a.alias_text.trim()} (${a.verification_status ?? "VERIFIED"})`,
                  ),
                ];
                return list.length > 0 ? list.join(", ") : "None (no aliases will be created)";
              })()}
            </li>
            {externalIds.length > 0 && (
              <li>
                <strong className="text-[#141413]">External IDs:</strong> {externalIds.length} attached
              </li>
            )}
          </ul>
          <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={isSubmitting}
              onClick={() => setConfirming(false)}
            >
              Edit Details
            </Button>
            <Button
              type="button"
              variant="primary"
              size="sm"
              disabled={isSubmitting}
              onClick={handleConfirmSubmit}
            >
              {isSubmitting ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <CheckCircle2 className="size-3.5" />
              )}
              Confirm &amp; Create Canonical
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex items-center justify-end gap-2 border-t border-[#deece4] pt-3">
          <Button type="button" variant="secondary" size="sm" disabled={isSubmitting} onClick={onCancel}>
            Cancel
          </Button>
          <Button
            type="button"
            variant="primary"
            size="sm"
            disabled={isSubmitting}
            onClick={handleReviewBeforeSubmit}
          >
            <CheckCircle2 className="size-3.5" />
            Review &amp; Approve New
          </Button>
        </div>
      )}
    </div>
  );
}
