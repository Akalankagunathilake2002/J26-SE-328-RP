"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  CheckCircle2,
  GitMerge,
  Loader2,
  RotateCcw,
  Search,
} from "lucide-react";

import {
  fetchSsksRoles,
  fetchSsksSkills,
  reviewCandidateEntity,
  type CandidateEntityItem,
  type DomainItem,
  type RoleItem,
  type SkillItem,
} from "@/lib/ssksApi";
import {
  buildMapExistingPayload,
  formatSsksReviewError,
  getCanonicalTargetId,
  validateMapExistingForm,
  type CanonicalSearchTarget,
} from "./candidateEntityHelpers";

export interface CandidateEntityMapExistingFormProps {
  candidate: CandidateEntityItem;
  domains: DomainItem[];
  onCancel: () => void;
  onSuccess: (updated: CandidateEntityItem) => void;
}

export function CandidateEntityMapExistingForm({
  candidate,
  domains,
  onCancel,
  onSuccess,
}: CandidateEntityMapExistingFormProps) {
  const activeDomains = domains.filter((d) => d.status === "ACTIVE");

  const [searchQuery, setSearchQuery] = useState(candidate.submitted_name);
  const [searchResults, setSearchResults] = useState<CanonicalSearchTarget[]>([]);
  const [isSearching, setIsSearching] = useState(true);
  const [searchError, setSearchError] = useState<{
    message: string;
    requiresRelogin?: boolean;
  } | null>(null);
  const [selectedTarget, setSelectedTarget] = useState<CanonicalSearchTarget | null>(null);
  const searchSeqRef = useRef(0);

  // Explicit alias opt-in defaults strictly to false.
  const [createAlias, setCreateAlias] = useState(false);
  const [aliasName, setAliasName] = useState(candidate.submitted_name);
  const [aliasVerificationStatus, setAliasVerificationStatus] = useState<"VERIFIED" | "UNVERIFIED">(
    "VERIFIED",
  );
  const [selectedDomains, setSelectedDomains] = useState<string[]>([]);
  const [reviewNote, setReviewNote] = useState("");
  const [confirming, setConfirming] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    requiresRelogin?: boolean;
  } | null>(null);

  const runCanonicalSearch = useCallback(
    async (queryText: string) => {
      const requestId = ++searchSeqRef.current;
      const trimmed = queryText.trim();
      setIsSearching(true);
      setSearchError(null);
      try {
        if (candidate.entity_type === "SKILL") {
          const skills: SkillItem[] = await fetchSsksSkills({
            status: "ACTIVE",
            search: trimmed || undefined,
            limit: 30,
            offset: 0,
          });
          if (searchSeqRef.current === requestId) {
            setSearchResults(
              skills
                .filter((s) => s.status === "ACTIVE")
                .map((item) => ({ kind: "SKILL", item })),
            );
          }
        } else {
          const roles: RoleItem[] = await fetchSsksRoles({
            status: "ACTIVE",
            search: trimmed || undefined,
            limit: 30,
            offset: 0,
          });
          if (searchSeqRef.current === requestId) {
            setSearchResults(
              roles
                .filter((r) => r.status === "ACTIVE")
                .map((item) => ({ kind: "ROLE", item })),
            );
          }
        }
      } catch (err) {
        if (searchSeqRef.current === requestId) {
          const formatted = formatSsksReviewError(err);
          setSearchError({
            message: formatted.message,
            requiresRelogin: formatted.requiresRelogin,
          });
          setSearchResults([]);
        }
      } finally {
        if (searchSeqRef.current === requestId) {
          setIsSearching(false);
        }
      }
    },
    [candidate.entity_type],
  );

  // Debounced server-side active canonical search (same entity_type only; avoids loading full taxonomy).
  useEffect(() => {
    const timer = setTimeout(() => {
      void runCanonicalSearch(searchQuery);
    }, 250);

    return () => {
      clearTimeout(timer);
    };
  }, [runCanonicalSearch, searchQuery]);

  const toggleDomain = (domainId: string) => {
    setConfirming(false);
    setSelectedDomains((prev) => {
      if (candidate.entity_type === "ROLE") {
        return prev.includes(domainId) ? [] : [domainId];
      }
      return prev.includes(domainId) ? prev.filter((id) => id !== domainId) : [...prev, domainId];
    });
  };

  const handleReviewBeforeSubmit = () => {
    const err = validateMapExistingForm({
      candidateEntityType: candidate.entity_type,
      target: selectedTarget,
      createAlias,
      aliasName,
      aliasVerificationStatus,
      domainIds: selectedDomains,
      reviewNote,
    });
    if (err) {
      setErrorInfo({ title: "Validation Error", message: err });
      return;
    }
    setErrorInfo(null);
    setConfirming(true);
  };

  const handleConfirmSubmit = async () => {
    const input = {
      candidateEntityType: candidate.entity_type,
      target: selectedTarget,
      createAlias,
      aliasName,
      aliasVerificationStatus,
      domainIds: selectedDomains,
      reviewNote,
    };
    const err = validateMapExistingForm(input);
    if (err) {
      setErrorInfo({ title: "Validation Error", message: err });
      setConfirming(false);
      return;
    }

    setIsSubmitting(true);
    setErrorInfo(null);
    try {
      const payload = buildMapExistingPayload(input);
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
    <div className="space-y-4 rounded-xl border-2 border-ink bg-[#f2fcff] p-4 hard-shadow-sm">
      <div className="flex items-start justify-between gap-2 border-b border-ink/15 pb-3">
        <div>
          <span className="inline-flex items-center gap-1 rounded-md border border-ink bg-[#7df9ff] px-2 py-0.5 text-[10px] font-black uppercase text-ink">
            <GitMerge className="size-3" />
            Map to Existing {candidate.entity_type}
          </span>
          <h4 className="mt-1.5 text-sm font-black text-ink">
            Map to Existing Canonical Entity
          </h4>
          <p className="text-xs text-muted">
            Links this candidate to an active {candidate.entity_type.toLowerCase()} without renaming or modifying the target concept. Mapping alone never creates an alias.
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

      {/* Server-Backed Same-Type Canonical Search */}
      <div className="space-y-2">
        <label className="block text-xs font-black text-ink">
          Search Active Canonical {candidate.entity_type}s <span className="text-red-600">*</span>
        </label>
        <div className="relative">
          <Search className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
          <input
            type="text"
            value={searchQuery}
            disabled={isSubmitting}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              setErrorInfo(null);
            }}
            placeholder={`Search active ${candidate.entity_type.toLowerCase()} by preferred name or ID...`}
            className="w-full rounded-lg border-2 border-ink bg-white py-2 pl-9 pr-8 text-xs font-medium text-ink focus:outline-none"
          />
          {isSearching && (
            <Loader2 className="absolute right-3 top-1/2 size-3.5 -translate-y-1/2 animate-spin text-muted" />
          )}
        </div>

        <div className="max-h-48 overflow-y-auto rounded-lg border-2 border-ink/20 bg-white divide-y divide-ink/10">
          {isSearching ? (
            <p className="p-3 text-xs text-muted text-center">
              Searching canonical entities...
            </p>
          ) : searchError ? (
            <div className="bg-[#ffbaba]/60 p-3 text-xs text-ink">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-2">
                  <AlertCircle className="mt-0.5 size-4 shrink-0 text-red-700" />
                  <div className="space-y-1">
                    <p className="font-black">Unable to search SSKS canonical entities. Please retry.</p>
                    <p className="font-medium text-ink/90">{searchError.message}</p>
                    {searchError.requiresRelogin && (
                      <Link
                        href="/login?next=/admin/candidates/entities"
                        className="inline-block font-black underline"
                      >
                        Sign in again
                      </Link>
                    )}
                  </div>
                </div>
                <button
                  type="button"
                  disabled={isSubmitting}
                  onClick={() => void runCanonicalSearch(searchQuery)}
                  className="inline-flex shrink-0 items-center gap-1 rounded border border-ink bg-white px-2.5 py-1 text-xs font-bold text-ink hover:bg-[#fff9f2] cursor-pointer"
                >
                  <RotateCcw className="size-3" />
                  Retry
                </button>
              </div>
            </div>
          ) : searchResults.length === 0 ? (
            <p className="p-3 text-xs text-muted text-center">
              No active canonical {candidate.entity_type.toLowerCase()}s matched &quot;{searchQuery}&quot;.
            </p>
          ) : (
            searchResults.map((entry) => {
              const id = getCanonicalTargetId(entry);
              const isSelected = selectedTarget && getCanonicalTargetId(selectedTarget) === id;
              return (
                <button
                  key={id}
                  type="button"
                  disabled={isSubmitting}
                  onClick={() => {
                    setSelectedTarget(entry);
                    setErrorInfo(null);
                    setConfirming(false);
                  }}
                  className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs transition-colors cursor-pointer ${
                    isSelected ? "bg-[#7df9ff]/40 font-black" : "hover:bg-[#fff9f2]"
                  }`}
                >
                  <div className="min-w-0">
                    <p className="truncate font-bold text-ink">{entry.item.preferred_name}</p>
                    <p className="font-mono text-[11px] text-muted">{id}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <span className="rounded border border-ink/30 bg-[#fff9f2] px-1.5 py-0.5 text-[10px] font-bold text-ink">
                      {entry.kind}
                    </span>
                    <span className="rounded border border-ink/30 bg-[#d0ffa4] px-1.5 py-0.5 text-[10px] font-black text-ink">
                      {entry.item.status}
                    </span>
                  </div>
                </button>
              );
            })
          )}
        </div>

        {selectedTarget && (
          <div className="rounded-lg border-2 border-ink bg-white p-2.5 text-xs flex items-center justify-between gap-2">
            <div>
              <span className="text-[10px] font-black uppercase text-muted block">
                Selected Target Canonical Entity
              </span>
              <span className="font-black text-ink">{selectedTarget.item.preferred_name}</span>{" "}
              <span className="font-mono text-[11px] text-muted">
                ({getCanonicalTargetId(selectedTarget)})
              </span>
            </div>
            <span className="rounded border border-ink bg-[#d0ffa4] px-2 py-0.5 text-[10px] font-black text-ink">
              {selectedTarget.kind} · {selectedTarget.item.status}
            </span>
          </div>
        )}
      </div>

      {/* Explicit Alias Opt-In */}
      <div className="space-y-2 rounded-lg border border-ink/25 bg-white p-3">
        <label className="flex items-start gap-2 text-xs cursor-pointer">
          <input
            type="checkbox"
            checked={createAlias}
            disabled={isSubmitting}
            onChange={(e) => {
              setCreateAlias(e.target.checked);
              setErrorInfo(null);
              setConfirming(false);
            }}
            className="mt-0.5 size-4 accent-ink"
          />
          <span>
            <strong className="font-black text-ink">
              Create submitted name as a verified alias
            </strong>
            <span className="block text-[11px] text-muted">
              Check this only if the term is a genuine synonym or alternative name — never for broader, narrower, or related concepts.
            </span>
          </span>
        </label>

        {createAlias && (
          <div className="grid grid-cols-1 gap-2 pt-1 sm:grid-cols-12">
            <div className="sm:col-span-8">
              <label className="block text-[11px] font-black text-ink">
                Explicit Alias Name <span className="text-red-600">*</span>
              </label>
              <input
                type="text"
                value={aliasName}
                disabled={isSubmitting}
                onChange={(e) => {
                  setAliasName(e.target.value);
                  setErrorInfo(null);
                  setConfirming(false);
                }}
                placeholder="Exact synonym to add..."
                className="mt-1 w-full rounded-lg border-2 border-ink bg-[#fff9f2] px-2.5 py-1.5 text-xs font-bold text-ink focus:outline-none"
              />
            </div>
            <div className="sm:col-span-4">
              <label className="block text-[11px] font-black text-ink">Status</label>
              <select
                value={aliasVerificationStatus}
                disabled={isSubmitting}
                onChange={(e) => {
                  setAliasVerificationStatus(e.target.value as "VERIFIED" | "UNVERIFIED");
                  setConfirming(false);
                }}
                className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-2 py-1.5 text-xs font-bold text-ink focus:outline-none"
              >
                <option value="VERIFIED">VERIFIED</option>
                <option value="UNVERIFIED">UNVERIFIED</option>
              </select>
            </div>
          </div>
        )}
      </div>

      {/* Domain Association Control */}
      {activeDomains.length > 0 && (
        <div>
          <label className="block text-xs font-black text-ink">
            {candidate.entity_type === "ROLE"
              ? "Canonical Domain Update (Optional)"
              : "Additive Domain Associations (Optional)"}
          </label>
          <p className="text-[11px] text-muted">
            {candidate.entity_type === "ROLE"
              ? "Optionally assign or replace the target role's single canonical domain."
              : "Selected domains are added to the target entity without removing its existing domain associations."}
          </p>
          {candidate.entity_type === "ROLE" ? (
            <select
              value={selectedDomains[0] || ""}
              disabled={isSubmitting}
              onChange={(e) => {
                const val = e.target.value;
                setConfirming(false);
                setSelectedDomains(val ? [val] : []);
              }}
              className="mt-1.5 w-full rounded-lg border-2 border-ink bg-white px-2.5 py-2 text-xs font-bold text-ink focus:outline-none cursor-pointer"
            >
              <option value="">Keep existing role domain</option>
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
          placeholder="Optional audit note explaining why this candidate maps here..."
          className="mt-1 w-full rounded-lg border-2 border-ink bg-white px-3 py-2 text-xs text-ink focus:outline-none"
        />
      </div>

      {confirming && selectedTarget ? (
        <div className="rounded-xl border-2 border-ink bg-[#ffefdc] p-3.5 space-y-2 text-xs">
          <p className="font-black text-ink uppercase tracking-wide text-[11px]">
            Confirm Mapping to Existing Canonical Entity
          </p>
          <ul className="space-y-1 text-ink">
            <li>
              <strong>Candidate:</strong> {candidate.submitted_name} ({candidate.entity_type})
            </li>
            <li>
              <strong>Selected Canonical Target:</strong> {selectedTarget.item.preferred_name} (
              <span className="font-mono">{getCanonicalTargetId(selectedTarget)}</span>)
            </li>
            <li>
              <strong>Alias Creation:</strong>{" "}
              {createAlias
                ? `Yes — "${aliasName.trim()}" (${aliasVerificationStatus})`
                : "No alias will be created"}
            </li>
            <li>
              <strong>Additive Domains:</strong>{" "}
              {selectedDomains.length > 0 ? selectedDomains.join(", ") : "None"}
            </li>
          </ul>
          <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
            <button
              type="button"
              disabled={isSubmitting}
              onClick={() => setConfirming(false)}
              className="rounded-lg border-2 border-ink bg-white px-3 py-1.5 text-xs font-bold text-ink cursor-pointer"
            >
              Edit Selection
            </button>
            <button
              type="button"
              disabled={isSubmitting}
              onClick={handleConfirmSubmit}
              className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#7df9ff] px-4 py-1.5 text-xs font-black text-ink hover:bg-[#5aeff7] disabled:opacity-50 cursor-pointer"
            >
              {isSubmitting ? (
                <Loader2 className="size-3.5 animate-spin" />
              ) : (
                <CheckCircle2 className="size-3.5" />
              )}
              Confirm &amp; Map Candidate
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
            className="inline-flex items-center gap-1.5 rounded-lg border-2 border-ink bg-[#7df9ff] px-4 py-2 text-xs font-black text-ink hover:bg-[#5aeff7] disabled:opacity-50 cursor-pointer"
          >
            <GitMerge className="size-3.5" />
            Review Mapping
          </button>
        </div>
      )}
    </div>
  );
}
