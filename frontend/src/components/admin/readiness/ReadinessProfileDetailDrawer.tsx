"use client";

import { useEffect, useState } from "react";
import { AlertCircle, Info, Loader2, X } from "lucide-react";

import type { IndustryProfileItem } from "@/lib/readinessApi";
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

export function ReadinessProfileDetailDrawer({
  profile,
  domainMap,
  onClose,
}: ReadinessProfileDetailDrawerProps) {
  const [liveProfile, setLiveProfile] = useState<IndustryProfileItem | null>(profile);
  const [canonicalRole, setCanonicalRole] = useState<RoleItem | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);

  useEffect(() => {
    if (!profile) return;
    let active = true;

    const load = async () => {
      await Promise.resolve();
      if (!active) return;
      setIsLoading(true);
      setDetailError(null);
      setCanonicalRole(null);

      try {
        const fetched = await fetchAdminIndustryProfileById(profile.industry_profile_id);
        if (!active) return;
        setLiveProfile(fetched);

        if (fetched.role_id && fetched.role_id.startsWith("RL-")) {
          try {
            const roleData = await fetchSsksRoleById(fetched.role_id);
            if (active) setCanonicalRole(roleData);
          } catch {
            // Optional canonical role metadata; do not fail drawer on lookup error
          }
        }
      } catch (err) {
        if (!active) return;
        setDetailError(
          formatReadinessAdminError(err, "Failed to load industry profile details.").message,
        );
      } finally {
        if (active) setIsLoading(false);
      }
    };

    void load();
    return () => {
      active = false;
    };
  }, [profile]);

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

  const current =
    liveProfile && liveProfile.industry_profile_id === profile.industry_profile_id
      ? liveProfile
      : profile;
  const resolvedDomain =
    current.domain_name ||
    (current.domain_id ? domainMap.get(current.domain_id) : undefined) ||
    current.domain ||
    current.domain_id ||
    "—";
  const isEligible = (current.profile_status ?? "").toUpperCase() === "PUBLISHED";

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-[#141413]/45 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-label={`Industry profile details for ${current.role_name}`}
      onClick={(e) => {
        if (e.target === e.currentTarget) {
          onClose();
        }
      }}
    >
      <div className="flex h-full w-full max-w-2xl flex-col border-l border-[#e4dfd5] bg-[#faf8f5] shadow-2xl">
        <div className="flex items-start justify-between gap-3 border-b border-[#e4dfd5] bg-white px-5 py-4 sm:px-6">
          <div className="min-w-0 space-y-1">
            <div className="flex flex-wrap items-center gap-2">
              <StatusBadge tone="violet" label={current.profile_type || "PROFILE"} />
              <StatusBadge status={current.profile_status || "UNKNOWN"} dot />
              <StatusBadge
                tone={isEligible ? "success" : "warning"}
                label={isEligible ? "Eligible for Readiness" : "Ineligible (Not Published)"}
              />
              {isLoading && <Loader2 className="size-3.5 animate-spin text-[#5b3df5]" />}
            </div>
            <h3 className="font-editorial text-xl font-semibold text-[#141413] break-words">
              {current.role_name}
            </h3>
            <p className="font-mono text-[11px] text-[#6b6979]">
              C03 Snapshot: {current.industry_profile_id}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close profile detail drawer"
            className="grid size-9 shrink-0 place-items-center rounded-full text-[#6b6979] transition-colors hover:bg-[#f4f2ee] hover:text-[#141413] cursor-pointer"
          >
            <X className="size-4.5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-5 space-y-5 sm:px-6">
          {detailError && (
            <div className="flex items-center gap-2 rounded-lg border border-[#f2d29b] bg-[#fffbf0] p-3 text-xs font-medium text-[#7b5812]">
              <AlertCircle className="size-4 shrink-0" />
              <span>Could not refresh live snapshot header: {detailError}.</span>
            </div>
          )}

          {/* Snapshot Metadata */}
          <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-3">
            <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
              Industry Snapshot Header
            </h4>
            <dl className="grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
              <div>
                <dt className="font-medium text-[#6b6979]">Canonical / Role ID</dt>
                <dd className="mt-0.5 font-mono font-semibold text-[#141413]">
                  {current.role_id || "—"}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Source C01 Profile ID</dt>
                <dd className="mt-0.5 font-mono text-[11px] text-[#141413] break-all">
                  {current.source_profile_id || "—"}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Primary Observed Title</dt>
                <dd className="mt-0.5 font-semibold text-[#141413]">
                  {current.primary_observed_title || current.role_name}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Career Level</dt>
                <dd className="mt-0.5 font-semibold text-[#141413]">
                  {current.career_level || "Not specified"}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Domain / Sector</dt>
                <dd className="mt-0.5 font-medium text-[#141413]">{resolvedDomain}</dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Snapshot Version</dt>
                <dd className="mt-0.5 font-mono font-semibold text-[#141413]">
                  {current.profile_version || "—"}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">C01 Publication Status</dt>
                <dd className="mt-0.5 font-semibold text-[#141413]">
                  {current.profile_status || "UNKNOWN"}
                </dd>
              </div>
              <div>
                <dt className="font-medium text-[#6b6979]">Published Timestamp</dt>
                <dd className="mt-0.5 font-medium text-[#141413]">
                  {formatDateTime(current.published_at)}
                </dd>
              </div>
            </dl>
          </section>

          {/* Optional Canonical Role Metadata from SSKS */}
          {canonicalRole && (
            <section className="rounded-xl border border-[#e4dfd5] bg-white p-4 space-y-2.5">
              <div className="flex items-center justify-between gap-2">
                <h4 className="text-[11px] font-semibold uppercase tracking-wider text-[#6b6979]">
                  Linked SSKS Canonical Role Context
                </h4>
                <StatusBadge status={canonicalRole.status} dot />
              </div>
              <p className="text-xs font-semibold text-[#141413]">
                {canonicalRole.preferred_name}{" "}
                <span className="font-mono font-normal text-[#6b6979]">
                  ({canonicalRole.role_id})
                </span>
              </p>
              <p className="text-xs text-[#4a4752]">
                {canonicalRole.description || (
                  <span className="italic text-[#8c8899]">No canonical description recorded.</span>
                )}
              </p>
            </section>
          )}

          {/* Backend Schema Contract Notice */}
          <section className="rounded-xl border border-[#ddd2ff] bg-[#f8f6ff] p-4 space-y-2 text-xs text-[#4a4752]">
            <p className="inline-flex items-center gap-1.5 font-semibold text-[#3d24b8]">
              <Info className="size-4 shrink-0" aria-hidden="true" />
              Requirements, Weights, Proficiencies &amp; Job Ad Evidence
            </p>
            <p>
              While C03 stores snapshot skill requirements, demand weights, nullable{" "}
              <code className="font-mono text-[11px]">required_proficiency_level</code>, observed job
              ad counts, and sample excerpts internally in <code className="font-mono text-[11px]">readiness.industry_profile_requirements</code>,{" "}
              <code className="font-mono text-[11px]">GET /readiness/industry-profiles/&#123;id&#125;</code> currently serializes the{" "}
              <code className="font-mono text-[11px]">IndustryProfileListItem</code> header schema only.
            </p>
            <p>
              To preserve C03 data integrity, NULL proficiencies and requirement weights are never inferred or fabricated here. Completed per-requirement breakdowns can be inspected on individual assessments under Analysis History.
            </p>
          </section>
        </div>

        <div className="flex items-center justify-end border-t border-[#e4dfd5] bg-white px-5 py-3.5 sm:px-6">
          <Button type="button" variant="secondary" size="sm" onClick={onClose}>
            Close
          </Button>
        </div>
      </div>
    </div>
  );
}
