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
  fetchSsksRoleById,
  fetchSsksRoles,
  fetchSsksSkillById,
  fetchSsksSkills,
  reviewCandidateEntity,
  type CandidateEntityItem,
  type DomainItem,
  type RoleItem,
  type SkillItem,
} from "@/lib/ssksApi";
import { Button, StatusBadge } from "@/components/admin/ui";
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
  initialTargetId?: string | null;
  initialDomainIds?: string[];
  initialReviewNote?: string;
  onCancel: () => void;
  onSuccess: (updated: CandidateEntityItem) => void;
}

export function CandidateEntityMapExistingForm({
  candidate,
  domains,
  initialTargetId = null,
  initialDomainIds,
  initialReviewNote = "",
  onCancel,
  onSuccess,
}: CandidateEntityMapExistingFormProps) {
  const activeDomains = domains.filter((d) => d.status === "ACTIVE");
  const activeDomainSet = new Set(activeDomains.map((d) => d.domain_id));
  const initialValidDomains = (initialDomainIds || []).filter((id) => activeDomainSet.has(id));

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
  const [selectedDomains, setSelectedDomains] = useState<string[]>(
    candidate.entity_type === "ROLE" ? initialValidDomains.slice(0, 1) : initialValidDomains,
  );
  const [reviewNote, setReviewNote] = useState(initialReviewNote);
  const [confirming, setConfirming] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    requiresRelogin?: boolean;
  } | null>(null);

  // Pre-select suggested canonical target when opened via "Use AI Suggestion".
  useEffect(() => {
    if (!initialTargetId) return;
    let mounted = true;
    const loadSuggested = async () => {
      try {
        if (candidate.entity_type === "SKILL") {
          const skill = await fetchSsksSkillById(initialTargetId);
          if (mounted && skill.status === "ACTIVE") {
            setSelectedTarget({ kind: "SKILL", item: skill });
          }
        } else {
          const role = await fetchSsksRoleById(initialTargetId);
          if (mounted && role.status === "ACTIVE") {
            setSelectedTarget({ kind: "ROLE", item: role });
          }
        }
      } catch {
        // Admin can still search manually if the suggested target fails to load.
      }
    };
    void loadSuggested();
    return () => {
      mounted = false;
    };
  }, [initialTargetId, candidate.entity_type]);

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
    <div className="space-y-4 rounded-xl border border-[#d6cef7] bg-[#f8f6ff] p-4 shadow-xs">
      <div className="flex items-start justify-between gap-2 border-b border-[#e6e0f8] pb-3">
        <div className="space-y-1">
          <StatusBadge tone="violet" label={`Map to Existing ${candidate.entity_type}`} />
          <h4 className="pt-1 font-editorial text-base font-semibold text-[#141413]">
            Map to Existing Canonical Entity
          </h4>
          <p className="text-xs text-[#6b6979]">
            Links this candidate to an active {candidate.entity_type.toLowerCase()} without renaming or modifying the target concept. Mapping alone never creates an alias.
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

      {/* Server-Backed Same-Type Canonical Search */}
      <div className="space-y-2">
        <label className="block text-xs font-semibold text-[#141413]">
          Search Active Canonical {candidate.entity_type}s <span className="text-[#c82d3d]">*</span>
        </label>
        <div className="relative">
          <Search className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-[#736f7e]" />
          <input
            type="text"
            value={searchQuery}
            disabled={isSubmitting}
            onChange={(e) => {
              setSearchQuery(e.target.value);
              setErrorInfo(null);
            }}
            placeholder={`Search active ${candidate.entity_type.toLowerCase()} by preferred name or ID...`}
            className="w-full rounded-lg border border-[#d8d3c8] bg-white py-2 pl-9 pr-8 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
          />
          {isSearching && (
            <Loader2 className="absolute right-3 top-1/2 size-3.5 -translate-y-1/2 animate-spin text-[#5b3df5]" />
          )}
        </div>

        <div className="max-h-48 overflow-y-auto rounded-lg border border-[#e4dfd5] bg-white divide-y divide-[#f0ece3]">
          {isSearching ? (
            <p className="p-3 text-xs text-[#6b6979] text-center">
              Searching canonical entities...
            </p>
          ) : searchError ? (
            <div className="bg-[#fff5f6] p-3 text-xs text-[#8f2631]">
              <div className="flex items-start justify-between gap-2">
                <div className="flex items-start gap-2">
                  <AlertCircle className="mt-0.5 size-4 shrink-0" />
                  <div className="space-y-1">
                    <p className="font-semibold">Unable to search SSKS canonical entities. Please retry.</p>
                    <p>{searchError.message}</p>
                    {searchError.requiresRelogin && (
                      <Link
                        href="/login?next=/admin/candidates/entities"
                        className="inline-block font-semibold underline"
                      >
                        Sign in again
                      </Link>
                    )}
                  </div>
                </div>
                <Button
                  type="button"
                  variant="secondary"
                  size="sm"
                  disabled={isSubmitting}
                  onClick={() => void runCanonicalSearch(searchQuery)}
                >
                  <RotateCcw className="size-3" />
                  Retry
                </Button>
              </div>
            </div>
          ) : searchResults.length === 0 ? (
            <p className="p-3 text-xs text-[#6b6979] text-center">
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
                    isSelected ? "bg-[#f4f1ff] font-semibold" : "hover:bg-[#faf8f5]"
                  }`}
                >
                  <div className="min-w-0">
                    <p className="truncate font-semibold text-[#141413]">{entry.item.preferred_name}</p>
                    <p className="font-mono text-[11px] text-[#6b6979]">{id}</p>
                  </div>
                  <div className="flex shrink-0 items-center gap-1.5">
                    <StatusBadge tone="neutral" label={entry.kind} />
                    <StatusBadge status={entry.item.status} />
                  </div>
                </button>
              );
            })
          )}
        </div>

        {selectedTarget && (
          <div className="rounded-lg border border-[#d6cef7] bg-white p-2.5 text-xs flex items-center justify-between gap-2">
            <div>
              <span className="text-[10px] font-semibold uppercase tracking-wider text-[#6b6979] block">
                Selected Target Canonical Entity
              </span>
              <span className="font-semibold text-[#141413]">{selectedTarget.item.preferred_name}</span>{" "}
              <span className="font-mono text-[11px] text-[#6b6979]">
                ({getCanonicalTargetId(selectedTarget)})
              </span>
            </div>
            <StatusBadge tone="success" label={`${selectedTarget.kind} · ${selectedTarget.item.status}`} />
          </div>
        )}
      </div>

      {/* Explicit Alias Opt-In */}
      <div className="space-y-2 rounded-lg border border-[#e4dfd5] bg-white p-3">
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
            className="mt-0.5 size-4 accent-[#5b3df5]"
          />
          <span>
            <strong className="font-semibold text-[#141413]">
              Create submitted name as a verified alias
            </strong>
            <span className="block text-[11px] text-[#6b6979]">
              Check this only if the term is a genuine synonym or alternative name — never for broader, narrower, or related concepts.
            </span>
          </span>
        </label>

        {createAlias && (
          <div className="grid grid-cols-1 gap-2 pt-1 sm:grid-cols-12">
            <div className="sm:col-span-8">
              <label className="block text-[11px] font-semibold text-[#141413]">
                Explicit Alias Name <span className="text-[#c82d3d]">*</span>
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
                className="mt-1 w-full rounded-lg border border-[#d8d3c8] bg-white px-2.5 py-1.5 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none"
              />
            </div>
            <div className="sm:col-span-4">
              <label className="block text-[11px] font-semibold text-[#141413]">Status</label>
              <select
                value={aliasVerificationStatus}
                disabled={isSubmitting}
                onChange={(e) => {
                  setAliasVerificationStatus(e.target.value as "VERIFIED" | "UNVERIFIED");
                  setConfirming(false);
                }}
                className="mt-1 w-full rounded-lg border border-[#d8d3c8] bg-white px-2 py-1.5 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none"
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
          <label className="block text-xs font-semibold text-[#141413]">
            {candidate.entity_type === "ROLE"
              ? "Canonical Domain Update (Optional)"
              : "Additive Domain Associations (Optional)"}
          </label>
          <p className="text-[11px] text-[#6b6979]">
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
              className="mt-1.5 w-full rounded-lg border border-[#d8d3c8] bg-white px-2.5 py-2 text-xs font-medium text-[#141413] focus:border-[#5b3df5] focus:outline-none cursor-pointer"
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
          placeholder="Optional audit note explaining why this candidate maps here..."
          className="mt-1.5 w-full rounded-lg border border-[#d8d3c8] bg-white px-3 py-2 text-xs text-[#141413] focus:border-[#5b3df5] focus:outline-none focus:ring-2 focus:ring-[#5b3df5]/15"
        />
      </div>

      {confirming && selectedTarget ? (
        <div className="rounded-xl border border-[#e2d4b7] bg-[#fffbf2] p-3.5 space-y-2 text-xs">
          <p className="font-semibold text-[#141413] uppercase tracking-wider text-[11px]">
            Confirm Mapping to Existing Canonical Entity
          </p>
          <ul className="space-y-1 text-[#4a4752]">
            <li>
              <strong className="text-[#141413]">Candidate:</strong> {candidate.submitted_name} ({candidate.entity_type})
            </li>
            <li>
              <strong className="text-[#141413]">Selected Canonical Target:</strong> {selectedTarget.item.preferred_name} (
              <span className="font-mono">{getCanonicalTargetId(selectedTarget)}</span>)
            </li>
            <li>
              <strong className="text-[#141413]">Alias Creation:</strong>{" "}
              {createAlias
                ? `Yes — "${aliasName.trim()}" (${aliasVerificationStatus})`
                : "No alias will be created"}
            </li>
            <li>
              <strong className="text-[#141413]">Additive Domains:</strong>{" "}
              {selectedDomains.length > 0 ? selectedDomains.join(", ") : "None"}
            </li>
          </ul>
          <div className="flex flex-wrap items-center justify-end gap-2 pt-2">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={isSubmitting}
              onClick={() => setConfirming(false)}
            >
              Edit Selection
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
              Confirm &amp; Map Candidate
            </Button>
          </div>
        </div>
      ) : (
        <div className="flex items-center justify-end gap-2 border-t border-[#e6e0f8] pt-3">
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
            <GitMerge className="size-3.5" />
            Review Mapping
          </Button>
        </div>
      )}
    </div>
  );
}
