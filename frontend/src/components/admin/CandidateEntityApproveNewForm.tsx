"use client";

import { useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  Loader2,
  Plus,
  ShieldCheck,
  Trash2,
} from "lucide-react";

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
  onCancel: () => void;
  onSuccess: (updated: CandidateEntityItem) => void;
}

export function CandidateEntityApproveNewForm({
  candidate,
  domains,
  sources,
  onCancel,
  onSuccess,
}: CandidateEntityApproveNewFormProps) {
  const activeDomains = domains.filter((d) => d.status === "ACTIVE");
  const activeDomainSet = new Set(activeDomains.map((d) => d.domain_id));
  const initialProposedDomains = (candidate.proposed_domain_ids || []).filter((id) =>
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
  const [reviewNote, setReviewNote] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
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
        requiresRelogin: formatted.requiresRelogin,
      });
      setConfirming(false);
    } finally {
      setIsSubmitting(false);
    }
  };

  return (
    <div className="space-y-4 rounded-xl border-2 border-ink bg-[#f9fff2] p-4 hard-shadow-sm">
      <div className="flex items-start justify-between gap-2 border-b border-ink/15 pb-3">
        <div>
          <span className="inline-flex items-center gap-1 rounded-md border border-ink bg-[#d0ffa4] px-2 py-0.5 text-[10px] font-black uppercase text-ink">
            <ShieldCheck className="size-3" />
            New Canonical {candidate.entity_type}
          </span>
          <h4 className="mt-1.5 text-sm font-black text-ink">
            Approve as New Canonical Entity
          </h4>
          <p className="text-xs text-muted">
            Creates a new active {candidate.entity_type === "SKILL" ? "SK-*" : "RL-*"} canonical concept. Aliases are only created if explicitly added below.
          </p>
        </div>
        <button
          type="button"
          onClick={onCancel}
          disabled={isSubmitting}
          className="text-xs font-bold text-muted underline hover:text-ink cursor-pointer"
        >
          Back
        </button>
      </div>

      {errorInfo && (
        <div className="rounded-lg border-2 border-ink bg-[#ffbaba] p-3 text-xs text-ink">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 size-4 shrink-0" />
            <div className="space-y-1">
              <p className="font-black">{errorInfo.title}</p>
              <p className="font-medium">{errorInfo.message}</p>
              {errorInfo.requiresRelogin && (
                <Link
                  href="/login?next=/admin/candidates/entities"
                  className="inline-block font-black underline"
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
          <label className="block text-xs font-black text-ink">
            Preferred Canonical Name <span className="text-red-600">*</span>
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
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs font-bold text-ink focus:outline-none"
          />
          <p className="mt-1 text-[11px] text-muted">
            Original submitted name stays preserved as &ldquo;{candidate.submitted_name}&rdquo;.
          </p>
        </div>

        <div>
          <label className="block text-xs font-black text-ink">Description</label>
          <textarea
            rows={2}
            value={description}
            disabled={isSubmitting}
            onChange={(e) => {
              setDescription(e.target.value);
              setConfirming(false);
            }}
            placeholder="Concise definition for taxonomy consumers..."
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs text-ink focus:outline-none"
          />
        </div>

        {/* SKILL-Only Fields (hidden for ROLE) */}
        {candidate.entity_type === "SKILL" && (
          <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-black text-ink">
                Skill Type <span className="text-red-600">*</span>
              </label>
              <select
                value={skillType}
                disabled={isSubmitting}
                onChange={(e) => {
                  setSkillType(e.target.value);
                  setErrorInfo(null);
                  setConfirming(false);
                }}
                className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 text-xs font-bold text-ink focus:outline-none cursor-pointer"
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
              <label className="block text-xs font-black text-ink">Skill Nature</label>
              <select
                value={skillNature}
                disabled={isSubmitting}
                onChange={(e) => {
                  setSkillNature(e.target.value);
                  setConfirming(false);
                }}
                className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 text-xs font-bold text-ink focus:outline-none cursor-pointer"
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
          <label className="block text-xs font-black text-ink">
            {candidate.entity_type === "ROLE"
              ? `Canonical Domain (${selectedDomains[0] ? selectedDomains[0] : "None"})`
              : `Active Domains (${selectedDomains.length} selected)`}
          </label>
          <p className="text-[11px] text-muted">
            {candidate.entity_type === "ROLE"
              ? "A canonical role may belong to at most one ACTIVE domain (optional)."
              : "Only existing ACTIVE taxonomy domains can be associated."}
          </p>
          {activeDomains.length === 0 ? (
            <p className="mt-1 text-xs italic text-muted">No active domains loaded.</p>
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
              className="mt-1.5 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 text-xs font-bold text-ink focus:outline-none cursor-pointer"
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
                    className={`rounded-lg border-2 px-2.5 py-1 text-[11px] font-bold transition-colors cursor-pointer ${
                      isSelected
                        ? "border-ink bg-[#7df9ff] text-ink"
                        : "border-ink/25 bg-white text-muted hover:border-ink hover:text-ink"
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
        <div className="space-y-2 rounded-lg border border-ink/20 bg-white p-3">
          <div className="flex items-center justify-between gap-2">
            <div>
              <p className="text-xs font-black text-ink">Explicit Alias Creation</p>
              <p className="text-[11px] text-muted">
                A canonical name identifies the primary concept; aliases are exact alternative names approved for matching.
              </p>
            </div>
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => {
                setAliases((prev) => [
                  ...prev,
                  { alias_text: "", verification_status: "VERIFIED", source_id: null },
                ]);
                setConfirming(false);
              }}
              className="inline-flex shrink-0 items-center gap-1 rounded-lg border-2 border-ink bg-[#fff9f2] px-2.5 py-1 text-[11px] font-black text-ink hover:bg-[#ffefdc] cursor-pointer"
            >
              <Plus className="size-3" />
              Add Alias
            </button>
          </div>

          {preferredDiffersFromSubmitted && (
            <label className="flex items-start gap-2 rounded-md border border-ink/15 bg-[#fff9f2] p-2 text-xs cursor-pointer">
              <input
                type="checkbox"
                checked={addSubmittedAsAlias}
                disabled={isSubmitting}
                onChange={(e) => {
                  setAddSubmittedAsAlias(e.target.checked);
                  setConfirming(false);
                }}
                className="mt-0.5 size-4 accent-ink"
              />
              <span>
                <strong className="font-black text-ink">
                  Approve original submitted name (&ldquo;{candidate.submitted_name}&rdquo;) as a verified alias
                </strong>
                <span className="block text-[11px] text-muted">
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
                  setConfirming(false);
                }}
                placeholder="Explicit synonym / alias..."
                className="sm:col-span-6 rounded-lg border border-ink bg-[#fff9f2] px-2.5 py-1.5 text-xs text-ink focus:outline-none"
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
                className="sm:col-span-4 rounded-lg border border-ink bg-white px-2 py-1.5 text-xs font-bold text-ink focus:outline-none"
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
                className="sm:col-span-2 inline-flex items-center justify-center rounded-lg border border-ink bg-[#ffbaba] px-2 py-1.5 text-xs font-bold text-ink cursor-pointer"
                aria-label="Remove alias row"
              >
                <Trash2 className="size-3.5" />
              </button>
            </div>
          ))}
        </div>

        {/* Optional External Identifiers */}
        {sources.length > 0 && (
          <div className="space-y-2 rounded-lg border border-ink/20 bg-white p-3">
            <div className="flex items-center justify-between gap-2">
              <div>
                <p className="text-xs font-black text-ink">External Identifiers (Optional)</p>
                <p className="text-[11px] text-muted">
                  Attach reference identifiers from registered taxonomy sources (e.g. ESCO URI, O*NET code).
                </p>
              </div>
              <button
                type="button"
                disabled={isSubmitting}
                onClick={() => {
                  setExternalIds((prev) => [
                    ...prev,
                    { source_id: sources[0]?.source_id || "", external_identifier: "" },
                  ]);
                  setConfirming(false);
                }}
                className="inline-flex shrink-0 items-center gap-1 rounded-lg border-2 border-ink bg-[#fff9f2] px-2.5 py-1 text-[11px] font-black text-ink hover:bg-[#ffefdc] cursor-pointer"
              >
                <Plus className="size-3" />
                Add External ID
              </button>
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
                  className="sm:col-span-5 rounded-lg border border-ink bg-white px-2 py-1.5 text-xs font-bold text-ink focus:outline-none"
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
                    setConfirming(false);
                  }}
                  placeholder="External ID / URI..."
                  className="sm:col-span-5 rounded-lg border border-ink bg-[#fff9f2] px-2.5 py-1.5 text-xs text-ink focus:outline-none"
                />
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={() => {
                    setExternalIds((prev) => prev.filter((_, i) => i !== idx));
                    setConfirming(false);
                  }}
                  className="sm:col-span-2 inline-flex items-center justify-center rounded-lg border border-ink bg-[#ffbaba] px-2 py-1.5 text-xs font-bold text-ink cursor-pointer"
                  aria-label="Remove external ID row"
                >
                  <Trash2 className="size-3.5" />
                </button>
              </div>
            ))}
          </div>
        )}

        <div>
          <label className="block text-xs font-black text-ink">Review Note (Optional)</label>
          <textarea
            rows={2}
            value={reviewNote}
            disabled={isSubmitting}
            onChange={(e) => {
              setReviewNote(e.target.value);
              setConfirming(false);
            }}
            placeholder="Optional audit note explaining approval..."
            className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs text-ink focus:outline-none"
          />
        </div>
      </div>

      {/* Confirmation Summary Box */}
      {confirming ? (
        <div className="rounded-xl border-2 border-ink bg-[#ffefdc] p-3.5 space-y-2 text-xs">
          <p className="font-black text-ink uppercase tracking-wide text-[11px]">
            Confirm New Canonical Creation
          </p>
          <ul className="space-y-1 text-ink">
            <li>
              <strong>Entity Type:</strong> {candidate.entity_type}
            </li>
            <li>
              <strong>Preferred Canonical Name:</strong> {preferredName.trim()}
            </li>
            {candidate.entity_type === "SKILL" && (
              <li>
                <strong>Classification:</strong> {skillType}
                {skillNature ? ` / ${skillNature}` : ""}
              </li>
            )}
            <li>
              <strong>Domains:</strong>{" "}
              {selectedDomains.length > 0 ? selectedDomains.join(", ") : "None"}
            </li>
            <li>
              <strong>Explicit Aliases:</strong>{" "}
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
                <strong>External IDs:</strong> {externalIds.length} attached
              </li>
            )}
          </ul>
          <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => setConfirming(false)}
              className="rounded-lg border-2 border-ink bg-white px-3 py-1.5 text-xs font-bold text-ink cursor-pointer"
            >
              Edit Details
            </button>
            <button
              type="button"
              disabled={isSubmitting}
              onClick={handleConfirmSubmit}
              className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#d0ffa4] px-4 py-1.5 text-xs font-black text-ink hover:bg-[#bdf58a] disabled:opacity-50 cursor-pointer"
            >
              {isSubmitting ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <CheckCircle2 className="size-3.5" />
              )}
              Confirm &amp; Create Canonical
            </button>
          </div>
        </div>
      ) : (
        <div className="flex items-center justify-end gap-2 border-t border-ink/15 pt-3">
          <button
            type="button"
            disabled={isSubmitting}
            onClick={onCancel}
            className="rounded-lg border-2 border-ink bg-white px-3.5 py-2 text-xs font-bold text-ink cursor-pointer"
          >
            Cancel
          </button>
          <button
            type="button"
            disabled={isSubmitting}
            onClick={handleReviewBeforeSubmit}
            className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#d0ffa4] px-4 py-2 text-xs font-black text-ink hover:bg-[#bdf58a] disabled:opacity-50 cursor-pointer"
          >
            <CheckCircle2 className="size-3.5" />
            Review &amp; Approve New
          </button>
        </div>
      )}
    </div>
  );
}
