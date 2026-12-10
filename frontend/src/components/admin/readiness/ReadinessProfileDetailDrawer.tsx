"use client";

import { useCallback, useEffect, useState } from "react";
import {
  AlertCircle,
  BookOpen,
  Briefcase,
  ChevronDown,
  ChevronUp,
  History,
  Info,
  Loader2,
  ShieldAlert,
  X,
} from "lucide-react";

import type {
  IndustryProfileDetailResponse,
  IndustryProfileItem,
  IndustryProfileRequirementItem,
} from "@/lib/readinessApi";
import {
  fetchAdminIndustryProfileById,
  formatReadinessAdminError,
} from "@/lib/readinessAdminApi";
import { fetchSsksRoleById, type RoleItem } from "@/lib/ssksApi";
import { Button, StatusBadge } from "@/components/admin/ui";

export interface ReadinessProfileDetailDrawerProps {
  profile: IndustryProfileItem | null;
  domainMap: Map<string, string>;
  onClose: () => void;
  onRequestPublicationChange?: (
    profile: IndustryProfileItem,
    action: "publish" | "unpublish",
  ) => void;
  isUpdatingPublication?: boolean;
  refreshToken?: number;
}

function formatDateTime(raw: string | null | undefined): string {
  if (!raw) return "—";
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  return parsed.toLocaleString("en-GB", {
    year: "numeric",
    month: "short",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function formatProfileTypeLabel(profileType: string | null | undefined): string {
  if (!profileType) return "Role";
  return profileType.toUpperCase() === "VACANCY" ? "Vacancy" : "Role";
}

function formatCareerLevel(careerLevel: string | null | undefined): string {
  if (!careerLevel) return "Not specified";
  return careerLevel.replace(/_/g, " ");
}

function formatNullableBoolean(value: boolean | null | undefined): string {
  if (value === null || value === undefined) return "Not specified (NULL)";
  return value ? "Yes" : "No";
}

export function ReadinessProfileDetailDrawer({
  profile,
  domainMap,
  onClose,
  onRequestPublicationChange,
  isUpdatingPublication = false,
  refreshToken = 0,
}: ReadinessProfileDetailDrawerProps) {
  const [activeProfileId, setActiveProfileId] = useState<string | null>(
    profile?.industry_profile_id ?? null,
  );
  const [detail, setDetail] = useState<IndustryProfileDetailResponse | null>(null);
  const [canonicalRole, setCanonicalRole] = useState<RoleItem | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [expandedEvidenceIds, setExpandedEvidenceIds] = useState<Record<string, boolean>>({});

  const loadDetailById = useCallback(async (targetProfileId: string, signal?: { active: boolean }) => {
    setIsLoading(true);
    setDetailError(null);
    setCanonicalRole(null);

    try {
      const fetched = await fetchAdminIndustryProfileById(targetProfileId);
      if (signal && !signal.active) return;
      setDetail(fetched);

      if (fetched.role_id && fetched.role_id.startsWith("RL-")) {
        try {
          const roleData = await fetchSsksRoleById(fetched.role_id);
          if (!signal || signal.active) {
            setCanonicalRole(roleData);
          }
        } catch {
          // Optional canonical role description lookup should not fail profile inspection
        }
      }
    } catch (err) {
      if (signal && !signal.active) return;
      setDetailError(
        formatReadinessAdminError(err, "Failed to load industry profile details.").message,
      );
    } finally {
      if (!signal || signal.active) {
        setIsLoading(false);
      }
    }
  }, []);

  useEffect(() => {
    const signal = { active: true };
    const run = async () => {
      await Promise.resolve();
      if (!signal.active) return;
      if (!profile) {
        setActiveProfileId(null);
        setDetail(null);
        return;
      }
      setActiveProfileId(profile.industry_profile_id);
      setExpandedEvidenceIds({});
      await loadDetailById(profile.industry_profile_id, signal);
    };
    void run();

    return () => {
      signal.active = false;
    };
  }, [profile, refreshToken, loadDetailById]);

  useEffect(() => {
    if (!profile) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        onClose();
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [profile, onClose]);

  if (!profile) return null;

  const current: IndustryProfileDetailResponse =
    detail && detail.industry_profile_id === activeProfileId ? detail : profile;

  const resolvedDomain =
    current.domain_name ||
    current.domain ||
    (current.domain_id ? domainMap.get(current.domain_id) : null) ||
    current.domain_id ||
    "Not assigned";

  const requirements: IndustryProfileRequirementItem[] = current.requirements ?? [];
  const requiredSkills = requirements.filter(
    (req) => req.importance?.toUpperCase() !== "PREFERRED",
  );
  const preferredSkills = requirements.filter(
    (req) => req.importance?.toUpperCase() === "PREFERRED",
  );
  const educationRequirements = current.education_requirements ?? [];
  const experienceRequirements = current.experience_requirements ?? [];
  const versionHistory = current.version_history ?? [];
  const governance = current.governance_capabilities;

  const descriptionText =
    current.description ||
    canonicalRole?.description ||
    null;

  const descriptionFromSsks = !current.description && Boolean(canonicalRole?.description);

  const logicalIdentity =
    current.profile_type?.toUpperCase() === "VACANCY"
      ? current.vacancy_id || current.source_profile_id || current.industry_profile_id
      : current.role_id || current.candidate_role_id || current.source_profile_id || current.industry_profile_id;

  function handleInspectVersion(targetId: string) {
    if (targetId === activeProfileId) return;
    setActiveProfileId(targetId);
    setExpandedEvidenceIds({});
    void loadDetailById(targetId);
  }

  function toggleEvidence(requirementId: string) {
    setExpandedEvidenceIds((prev) => ({
      ...prev,
      [requirementId]: !prev[requirementId],
    }));
  }

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#17141f]/40 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="profile-detail-title"
    >
      <div className="flex h-full w-full max-w-3xl flex-col border-l border-[#e4dfd5] bg-[#faf8f5] shadow-2xl">
        <div className="flex items-start justify-between gap-4 border-b border-[#e4dfd5] bg-white px-6 py-5">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-2">
              <span className="rounded-md bg-[#ede8fd] px-2 py-0.5 text-[11px] font-semibold uppercase tracking-wide text-[#5b3df5]">
                {formatProfileTypeLabel(current.profile_type)} Profile
              </span>
              {current.profile_version && (
                <span className="rounded-md bg-[#faf8f5] px-2 py-0.5 font-mono text-xs text-[#6f687a]">
                  {current.profile_version}
                </span>
              )}
              {current.profile_status && (
                <StatusBadge
                  status={current.profile_status}
                  label={current.profile_status === "DRAFT" ? "UNPUBLISHED" : undefined}
                />
              )}
              {current.is_eligible_for_readiness === true && (
                <StatusBadge status="ELIGIBLE" tone="success" />
              )}
              {current.is_eligible_for_readiness === false && (
                <StatusBadge status="INELIGIBLE" tone="neutral" />
              )}
            </div>
            <h2
              id="profile-detail-title"
              className="mt-2 font-[family-name:var(--font-fraunces)] text-xl font-bold text-[#17141f]"
            >
              {current.role_name || current.primary_observed_title || "Industry Profile"}
            </h2>
            {current.primary_observed_title &&
              current.primary_observed_title !== current.role_name && (
                <p className="mt-0.5 text-xs text-[#6f687a]">
                  Observed title: {current.primary_observed_title}
                </p>
              )}
          </div>
          <div className="flex shrink-0 items-center gap-2">
            {onRequestPublicationChange && current.source_profile_id && (
              <Button
                type="button"
                variant="secondary"
                size="sm"
                loading={isUpdatingPublication}
                onClick={() =>
                  onRequestPublicationChange(
                    current,
                    current.profile_status === "PUBLISHED" ? "unpublish" : "publish",
                  )
                }
              >
                {current.profile_status === "PUBLISHED" ? "Unpublish" : "Publish"}
              </Button>
            )}
            <Button
              type="button"
              variant="ghost"
              size="sm"
              onClick={onClose}
              aria-label="Close profile detail drawer"
            >
              <X className="h-4 w-4" />
            </Button>
          </div>
        </div>

        <div className="flex-1 space-y-5 overflow-y-auto px-6 py-5">
          {isLoading && (
            <div className="flex items-center gap-2 rounded-xl border border-[#e4dfd5] bg-white px-4 py-3 text-xs text-[#6f687a]">
              <Loader2 className="h-4 w-4 animate-spin text-[#5b3df5]" />
              Loading full assessment snapshot, skill requirements, and version history...
            </div>
          )}

          {detailError && (
            <div className="flex items-start gap-2.5 rounded-xl border border-[#d64545]/25 bg-[#fdecec] px-4 py-3 text-xs text-[#b42318]">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" />
              <span>{detailError}</span>
            </div>
          )}

          {current.eligibility_reason && (
            <div className="flex items-start gap-2.5 rounded-xl border border-[#e4dfd5] bg-white px-4 py-3 text-xs text-[#6f687a]">
              <Info className="mt-0.5 h-4 w-4 shrink-0 text-[#5b3df5]" />
              <div>
                <p className="font-semibold text-[#17141f]">Readiness Eligibility Assessment</p>
                <p className="mt-0.5 leading-relaxed">{current.eligibility_reason}</p>
              </div>
            </div>
          )}

          {/* Profile identity & lifecycle summary */}
          <section className="rounded-2xl border border-[#e4dfd5] bg-white p-5">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-[#6f687a]">
              Profile Identity &amp; Lifecycle
            </h3>
            <dl className="mt-3 grid gap-3 sm:grid-cols-2">
              <div className="rounded-xl bg-[#faf8f5] px-3.5 py-2.5">
                <dt className="text-[11px] font-medium uppercase tracking-wide text-[#6f687a]">
                  Logical Profile Identity
                </dt>
                <dd className="mt-0.5 break-all font-mono text-xs font-medium text-[#17141f]">
                  {logicalIdentity}
                </dd>
              </div>
              <div className="rounded-xl bg-[#faf8f5] px-3.5 py-2.5">
                <dt className="text-[11px] font-medium uppercase tracking-wide text-[#6f687a]">
                  Domain
                </dt>
                <dd className="mt-0.5 text-sm font-medium text-[#17141f]">{resolvedDomain}</dd>
              </div>
              <div className="rounded-xl bg-[#faf8f5] px-3.5 py-2.5">
                <dt className="text-[11px] font-medium uppercase tracking-wide text-[#6f687a]">
                  Career Level
                </dt>
                <dd className="mt-0.5 text-sm font-medium text-[#17141f]">
                  {formatCareerLevel(current.career_level)}
                </dd>
              </div>
              <div className="rounded-xl bg-[#faf8f5] px-3.5 py-2.5">
                <dt className="text-[11px] font-medium uppercase tracking-wide text-[#6f687a]">
                  Mapping &amp; Observations
                </dt>
                <dd className="mt-0.5 text-sm font-medium text-[#17141f]">
                  {current.mapping_status || "UNSPECIFIED"}
                  {current.job_posting_count !== null && current.job_posting_count !== undefined
                    ? ` · ${current.job_posting_count} postings`
                    : ""}
                </dd>
              </div>
              <div className="rounded-xl bg-[#faf8f5] px-3.5 py-2.5">
                <dt className="text-[11px] font-medium uppercase tracking-wide text-[#6f687a]">
                  Last Published / Updated
                </dt>
                <dd className="mt-0.5 text-sm font-medium text-[#17141f]">
                  {formatDateTime(current.published_at ?? current.source_created_at)}
                </dd>
              </div>
              <div className="rounded-xl bg-[#faf8f5] px-3.5 py-2.5">
                <dt className="text-[11px] font-medium uppercase tracking-wide text-[#6f687a]">
                  Snapshot Synchronised At
                </dt>
                <dd className="mt-0.5 text-sm font-medium text-[#17141f]">
                  {formatDateTime(current.received_at)}
                </dd>
              </div>
              <div className="rounded-xl bg-[#faf8f5] px-3.5 py-2.5 sm:col-span-2">
                <dt className="text-[11px] font-medium uppercase tracking-wide text-[#6f687a]">
                  Snapshot Record Reference
                </dt>
                <dd className="mt-0.5 break-all font-mono text-xs text-[#6f687a]">
                  {current.industry_profile_id}
                  {current.source_profile_id ? ` (Upstream: ${current.source_profile_id})` : ""}
                </dd>
              </div>
            </dl>
          </section>

          {/* Role or vacancy description */}
          <section className="rounded-2xl border border-[#e4dfd5] bg-white p-5">
            <div className="flex items-center justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#6f687a]">
                {formatProfileTypeLabel(current.profile_type)} Description
              </h3>
              {descriptionFromSsks && (
                <span className="rounded-md bg-[#faf8f5] px-2 py-0.5 text-[11px] text-[#6f687a]">
                  From Shared Skill Knowledge Service (SSKS)
                </span>
              )}
            </div>
            <p className="mt-2.5 text-sm leading-relaxed text-[#17141f]">
              {descriptionText ?? (
                <span className="text-[#6f687a]">
                  No description recorded in this profile snapshot (NULL).
                </span>
              )}
            </p>
          </section>

          {/* Skill requirements breakdown */}
          <section className="rounded-2xl border border-[#e4dfd5] bg-white p-5">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#6f687a]">
                Skill Requirements ({requirements.length})
              </h3>
              <div className="flex items-center gap-2 text-xs text-[#6f687a]">
                <span>Required: {requiredSkills.length}</span>
                <span>·</span>
                <span>Preferred: {preferredSkills.length}</span>
              </div>
            </div>

            {requirements.length === 0 ? (
              <p className="mt-3 text-sm text-[#6f687a]">
                {isLoading
                  ? "Loading skill requirements..."
                  : "No skill requirements recorded for this profile snapshot."}
              </p>
            ) : (
              <div className="mt-3 space-y-2.5">
                {requirements.map((req) => {
                  const isEvidenceOpen = Boolean(expandedEvidenceIds[req.id]);
                  const hasEvidence = req.sample_evidence && req.sample_evidence.length > 0;
                  const proficiencyDisplay =
                    req.required_proficiency_level ||
                    (req.required_proficiency_score !== null &&
                    req.required_proficiency_score !== undefined
                      ? `Score ${req.required_proficiency_score}`
                      : null);

                  return (
                    <div
                      key={req.id}
                      className="rounded-xl border border-[#e4dfd5] bg-[#faf8f5] p-3.5"
                    >
                      <div className="flex flex-wrap items-start justify-between gap-2">
                        <div className="min-w-0">
                          <div className="flex flex-wrap items-center gap-1.5">
                            <span className="text-sm font-semibold text-[#17141f]">
                              {req.standard_name}
                            </span>
                            <StatusBadge
                              status={req.importance ?? "UNSPECIFIED"}
                              tone={
                                req.importance?.toUpperCase() === "REQUIRED"
                                  ? "violet"
                                  : "neutral"
                              }
                            />
                            <span className="rounded-md bg-white px-2 py-0.5 text-[11px] font-medium text-[#6f687a] border border-[#e4dfd5]">
                              {req.skill_type}
                            </span>
                          </div>
                          {req.primary_observed_term &&
                            req.primary_observed_term !== req.standard_name && (
                              <p className="mt-0.5 text-xs text-[#6f687a]">
                                Observed term: {req.primary_observed_term}
                              </p>
                            )}
                        </div>
                        <div className="text-right text-xs">
                          <p className="font-semibold text-[#17141f]">
                            Weight: {Number(req.demand_weight).toFixed(3)}
                          </p>
                          <p className="text-[#6f687a]">
                            {req.job_ads_containing_skill !== null &&
                            req.job_ads_containing_skill !== undefined
                              ? `${req.job_ads_containing_skill} job ads`
                              : "Ad count unspecified"}
                          </p>
                        </div>
                      </div>

                      <div className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t border-[#e4dfd5]/80 pt-2 text-xs">
                        <div className="text-[#6f687a]">
                          <span className="font-medium text-[#17141f]">Required proficiency: </span>
                          {proficiencyDisplay ?? (
                            <span className="text-[#6f687a]">Not specified (NULL)</span>
                          )}
                        </div>
                        {hasEvidence ? (
                          <button
                            type="button"
                            onClick={() => toggleEvidence(req.id)}
                            className="inline-flex items-center gap-1 font-medium text-[#5b3df5] hover:underline"
                          >
                            Evidence ({req.sample_evidence.length})
                            {isEvidenceOpen ? (
                              <ChevronUp className="h-3.5 w-3.5" />
                            ) : (
                              <ChevronDown className="h-3.5 w-3.5" />
                            )}
                          </button>
                        ) : (
                          <span className="text-[#6f687a]">No evidence excerpts</span>
                        )}
                      </div>

                      {isEvidenceOpen && hasEvidence && (
                        <div className="mt-2.5 space-y-2 border-t border-[#e4dfd5]/80 pt-2.5">
                          {req.sample_evidence.map((ev) => (
                            <div
                              key={ev.id}
                              className="rounded-lg border border-[#e4dfd5] bg-white px-3 py-2 text-xs"
                            >
                              <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] text-[#6f687a]">
                                <span>
                                  Source: <strong className="text-[#17141f]">{ev.site}</strong> · Job{" "}
                                  <span className="font-mono">{ev.job_id}</span>
                                </span>
                                {ev.source_date && <span>{formatDateTime(ev.source_date)}</span>}
                              </div>
                              <p className="mt-1 leading-relaxed text-[#17141f]">
                                “{ev.text_excerpt}”
                              </p>
                            </div>
                          ))}
                        </div>
                      )}
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Education and experience requirements */}
          <div className="grid gap-4 sm:grid-cols-2">
            <section className="rounded-2xl border border-[#e4dfd5] bg-white p-5">
              <div className="flex items-center gap-2">
                <BookOpen className="h-4 w-4 text-[#5b3df5]" />
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[#6f687a]">
                  Education Requirements ({educationRequirements.length})
                </h3>
              </div>
              {educationRequirements.length === 0 ? (
                <p className="mt-2.5 text-xs text-[#6f687a]">
                  No education requirements recorded (NULL).
                </p>
              ) : (
                <div className="mt-3 space-y-2.5">
                  {educationRequirements.map((edu) => (
                    <div
                      key={edu.id}
                      className="rounded-xl border border-[#e4dfd5] bg-[#faf8f5] p-3 text-xs"
                    >
                      <p className="font-semibold text-[#17141f]">{edu.qualification_level}</p>
                      <p className="mt-1 text-[#6f687a]">
                        Completion: {edu.completion_requirement || "Not specified"}
                      </p>
                      <p className="mt-0.5 text-[#6f687a]">
                        Mandatory: {formatNullableBoolean(edu.is_mandatory)}
                      </p>
                      {edu.accepted_fields.length > 0 && (
                        <p className="mt-0.5 text-[#6f687a]">
                          Fields: {edu.accepted_fields.join(", ")}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>

            <section className="rounded-2xl border border-[#e4dfd5] bg-white p-5">
              <div className="flex items-center gap-2">
                <Briefcase className="h-4 w-4 text-[#5b3df5]" />
                <h3 className="text-xs font-semibold uppercase tracking-wide text-[#6f687a]">
                  Experience Requirements ({experienceRequirements.length})
                </h3>
              </div>
              {experienceRequirements.length === 0 ? (
                <p className="mt-2.5 text-xs text-[#6f687a]">
                  No experience requirements recorded (NULL).
                </p>
              ) : (
                <div className="mt-3 space-y-2.5">
                  {experienceRequirements.map((exp) => (
                    <div
                      key={exp.id}
                      className="rounded-xl border border-[#e4dfd5] bg-[#faf8f5] p-3 text-xs"
                    >
                      <p className="font-semibold text-[#17141f]">
                        Minimum years:{" "}
                        {exp.minimum_years !== null && exp.minimum_years !== undefined
                          ? `${exp.minimum_years} yrs`
                          : "Not specified (NULL)"}
                      </p>
                      <p className="mt-1 text-[#6f687a]">
                        Relevant experience required:{" "}
                        {formatNullableBoolean(exp.relevant_experience_required)}
                      </p>
                      {exp.accepted_experience_types.length > 0 && (
                        <p className="mt-0.5 text-[#6f687a]">
                          Types: {exp.accepted_experience_types.join(", ")}
                        </p>
                      )}
                    </div>
                  ))}
                </div>
              )}
            </section>
          </div>

          {/* Version history */}
          <section className="rounded-2xl border border-[#e4dfd5] bg-white p-5">
            <div className="flex items-center gap-2">
              <History className="h-4 w-4 text-[#5b3df5]" />
              <h3 className="text-xs font-semibold uppercase tracking-wide text-[#6f687a]">
                Version History ({versionHistory.length})
              </h3>
            </div>
            {versionHistory.length === 0 ? (
              <p className="mt-2.5 text-xs text-[#6f687a]">
                Only the selected profile snapshot is currently synchronised in the Career Readiness
                Engine (C03).
              </p>
            ) : (
              <div className="mt-3 space-y-2">
                {versionHistory.map((ver) => {
                  const isActive = ver.industry_profile_id === current.industry_profile_id;
                  return (
                    <div
                      key={ver.industry_profile_id}
                      className={`flex flex-wrap items-center justify-between gap-3 rounded-xl border px-3.5 py-2.5 text-xs ${
                        isActive
                          ? "border-[#5b3df5]/40 bg-[#ede8fd]/40"
                          : "border-[#e4dfd5] bg-[#faf8f5]"
                      }`}
                    >
                      <div className="min-w-0">
                        <div className="flex flex-wrap items-center gap-2">
                          <span className="font-mono font-semibold text-[#17141f]">
                            {ver.profile_version}
                          </span>
                          <StatusBadge
                            status={ver.profile_status}
                            label={ver.profile_status === "DRAFT" ? "UNPUBLISHED" : undefined}
                          />
                          {ver.is_current && (
                            <span className="rounded-md bg-[#ede8fd] px-2 py-0.5 text-[11px] font-medium text-[#5b3df5]">
                              Viewing
                            </span>
                          )}
                        </div>
                        <p className="mt-1 text-[#6f687a]">
                          Published / updated:{" "}
                          {formatDateTime(ver.published_at ?? ver.source_created_at)} · Synchronised:{" "}
                          {formatDateTime(ver.received_at)}
                        </p>
                      </div>
                      <Button
                        type="button"
                        variant={isActive ? "secondary" : "ghost"}
                        size="sm"
                        disabled={isActive}
                        onClick={() => handleInspectVersion(ver.industry_profile_id)}
                      >
                        {isActive ? "Current View" : "Inspect Version"}
                      </Button>
                    </div>
                  );
                })}
              </div>
            )}
          </section>

          {/* Profile publication & governance ownership notice */}
          <section className="rounded-2xl border border-[#e4dfd5] bg-[#faf8f5] p-5">
            <div className="flex items-start gap-2.5">
              <ShieldAlert className="mt-0.5 h-4 w-4 shrink-0 text-[#5b3df5]" />
              <div className="min-w-0 flex-1 text-xs">
                <p className="font-semibold text-[#17141f]">
                  Publication &amp; Version Governance Ownership
                </p>
                <p className="mt-1 leading-relaxed text-[#6f687a]">
                  Industry profile authoring, publication, archiving, and version recovery belong
                  to {governance?.owner_component ?? "Job Market Intelligence (C01)"}. The Career
                  Readiness Engine (C03) stores immutable assessment snapshots and does not alter
                  upstream published profiles.
                </p>

                <div className="mt-3 grid gap-2 sm:grid-cols-2">
                  <div className="rounded-lg border border-[#e4dfd5] bg-white px-3 py-2">
                    <span className="font-medium text-[#17141f]">Inspect Historical Versions</span>
                    <p className="mt-0.5 text-[#146c43]">Supported in this drawer</p>
                  </div>
                  <div className="rounded-lg border border-[#e4dfd5] bg-white px-3 py-2">
                    <span className="font-medium text-[#17141f]">Publish / Unpublish Profile</span>
                    <p
                      className={`mt-0.5 ${governance?.can_publish ? "text-[#146c43]" : "text-[#6f687a]"}`}
                    >
                      {governance?.can_publish
                        ? "Supported via Job Market Intelligence (C01)"
                        : "Requires Job Market Intelligence (C01) governance contract"}
                    </p>
                  </div>
                  <div className="rounded-lg border border-[#e4dfd5] bg-white px-3 py-2">
                    <span className="font-medium text-[#17141f]">Edit Profile Metadata</span>
                    <p className="mt-0.5 text-[#6f687a]">
                      {governance?.can_edit_metadata
                        ? "Supported"
                        : "Requires Job Market Intelligence (C01) metadata contract"}
                    </p>
                  </div>
                  <div className="rounded-lg border border-[#e4dfd5] bg-white px-3 py-2">
                    <span className="font-medium text-[#17141f]">Recover Earlier Version</span>
                    <p className="mt-0.5 text-[#6f687a]">
                      {governance?.can_recover_version
                        ? "Supported"
                        : "Must create a new upstream version in C01"}
                    </p>
                  </div>
                </div>

                {governance?.missing_upstream_contracts &&
                  governance.missing_upstream_contracts.length > 0 && (
                    <div className="mt-3 rounded-lg border border-[#e4dfd5] bg-white px-3 py-2 text-[11px] text-[#6f687a]">
                      <p className="font-semibold text-[#17141f]">
                        Missing Upstream Governance Contracts
                      </p>
                      <ul className="mt-1 list-disc space-y-0.5 pl-4">
                        {governance.missing_upstream_contracts.map((item) => (
                          <li key={item}>{item}</li>
                        ))}
                      </ul>
                    </div>
                  )}
              </div>
            </div>
          </section>
        </div>

        <div className="flex items-center justify-end border-t border-[#e4dfd5] bg-white px-6 py-4">
          <Button type="button" variant="secondary" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    </div>
  );
}
