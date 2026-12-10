"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRightLeft,
  CheckCircle2,
  Eye,
  RefreshCw,
  RotateCcw,
} from "lucide-react";

import type { IndustryProfileItem, IndustryProfileStatus } from "@/lib/readinessApi";
import {
  fetchAdminIndustryProfiles,
  formatReadinessAdminError,
  updateAdminIndustryProfilePublication,
} from "@/lib/readinessAdminApi";
import type { DomainItem } from "@/lib/ssksApi";
import {
  Button,
  ConfirmationModal,
  DEFAULT_ADMIN_PAGE_SIZE,
  DataTable,
  FilterBar,
  PageHeader,
  Pagination,
  SearchInput,
  SelectFilter,
  StatusBadge,
  buttonClasses,
  type DataTableColumn,
} from "@/components/admin/ui";
import { ReadinessProfileDetailDrawer } from "./ReadinessProfileDetailDrawer";

export type ProfileCatalogueKind = "ROLE" | "VACANCY";

export interface ReadinessProfilesViewProps {
  profileType?: ProfileCatalogueKind;
  initialProfiles?: IndustryProfileItem[];
  initialDomains?: DomainItem[];
  initialError?: string | null;
}

const STATUS_OPTIONS = [
  { value: "PUBLISHED", label: "Published (Eligible)" },
  { value: "DRAFT", label: "Unpublished (Ineligible)" },
  { value: "ARCHIVED", label: "Archived (Ineligible)" },
];

const CAREER_LEVEL_OPTIONS = [
  { value: "", label: "All Career Levels" },
  { value: "INTERN", label: "Intern" },
  { value: "TRAINEE", label: "Trainee" },
  { value: "JUNIOR", label: "Junior" },
  { value: "MID_LEVEL", label: "Mid Level" },
  { value: "SENIOR", label: "Senior" },
  { value: "LEAD", label: "Lead" },
  { value: "PRINCIPAL", label: "Principal" },
  { value: "EXECUTIVE", label: "Executive" },
];

function formatDate(raw: string | null | undefined): string {
  if (!raw) return "—";
  const parsed = new Date(raw);
  if (Number.isNaN(parsed.getTime())) return raw;
  return parsed.toLocaleDateString("en-GB", {
    year: "numeric",
    month: "short",
    day: "2-digit",
  });
}

function formatCareerLevel(value: string | null | undefined): string {
  if (!value) return "Not specified";
  return value.replace(/_/g, " ");
}

function formatProfileVersion(version: string | null | undefined): string {
  if (!version) return "—";
  return /^v/i.test(version) ? version : `v${version}`;
}

export function ReadinessProfilesView({
  profileType = "ROLE",
  initialProfiles,
  initialDomains = [],
  initialError = null,
}: ReadinessProfilesViewProps) {
  const isVacancy = profileType === "VACANCY";
  const catalogueLabel = isVacancy ? "Vacancy Profiles" : "Role Profiles";
  const siblingHref = isVacancy
    ? "/admin/readiness/profiles/roles"
    : "/admin/readiness/profiles/vacancies";
  const siblingLabel = isVacancy ? "Role Profiles" : "Vacancy Profiles";
  const currentPath = isVacancy
    ? "/admin/readiness/profiles/vacancies"
    : "/admin/readiness/profiles/roles";

  const hasSeed = initialProfiles !== undefined;

  const [profiles, setProfiles] = useState<IndustryProfileItem[]>(initialProfiles ?? []);
  const [statusFilter, setStatusFilter] = useState<IndustryProfileStatus>("PUBLISHED");
  const [domainFilter, setDomainFilter] = useState("");
  const [careerLevelFilter, setCareerLevelFilter] = useState("");
  const [searchInput, setSearchInput] = useState("");
  const [page, setPage] = useState(1);
  const [pageSize, setPageSize] = useState(DEFAULT_ADMIN_PAGE_SIZE);
  const [isLoading, setIsLoading] = useState<boolean>(!hasSeed && !initialError);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
    requiresRelogin?: boolean;
  } | null>(() =>
    initialError
      ? { title: `Failed to Load ${catalogueLabel}`, message: initialError }
      : null,
  );
  const [selectedProfile, setSelectedProfile] = useState<IndustryProfileItem | null>(null);
  const [pendingPublication, setPendingPublication] = useState<{
    profile: IndustryProfileItem;
    action: "publish" | "unpublish";
  } | null>(null);
  const [updatingPublication, setUpdatingPublication] = useState(false);
  const [publicationFeedback, setPublicationFeedback] = useState<{
    type: "success" | "error";
    message: string;
  } | null>(null);
  const [drawerRefreshToken, setDrawerRefreshToken] = useState(0);

  const skipInitialFetchRef = useRef<boolean>(hasSeed && !initialError);
  const requestSeqRef = useRef(0);

  const domainMap = useMemo(
    () => new Map(initialDomains.map((d) => [d.domain_id, d.name])),
    [initialDomains],
  );

  const domainOptions = useMemo(
    () => [
      { value: "", label: "All Domains" },
      ...initialDomains.map((d) => ({ value: d.domain_id, label: `${d.name} (${d.domain_id})` })),
    ],
    [initialDomains],
  );

  const loadProfiles = useCallback(async () => {
    const seq = ++requestSeqRef.current;
    setIsLoading(true);
    setErrorInfo(null);
    try {
      const rows = await fetchAdminIndustryProfiles({
        profile_type: profileType,
        status: statusFilter,
        domain_id: domainFilter || undefined,
        career_level: careerLevelFilter || undefined,
        latest_only: true,
      });
      if (seq !== requestSeqRef.current) return;
      setProfiles(rows);
      setPage(1);
    } catch (err) {
      if (seq !== requestSeqRef.current) return;
      setProfiles([]);
      setErrorInfo(
        formatReadinessAdminError(
          err,
          `Failed to load ${isVacancy ? "vacancy" : "role"} profiles.`,
        ),
      );
    } finally {
      if (seq === requestSeqRef.current) setIsLoading(false);
    }
  }, [profileType, statusFilter, domainFilter, careerLevelFilter, isVacancy]);

  useEffect(() => {
    if (skipInitialFetchRef.current) {
      skipInitialFetchRef.current = false;
      return;
    }
    let active = true;
    const seq = ++requestSeqRef.current;
    const run = async () => {
      await Promise.resolve();
      if (!active || seq !== requestSeqRef.current) return;
      setIsLoading(true);
      setErrorInfo(null);
      try {
        const rows = await fetchAdminIndustryProfiles({
          profile_type: profileType,
          status: statusFilter,
          domain_id: domainFilter || undefined,
          career_level: careerLevelFilter || undefined,
          latest_only: true,
        });
        if (!active || seq !== requestSeqRef.current) return;
        setProfiles(rows);
        setPage(1);
      } catch (err) {
        if (!active || seq !== requestSeqRef.current) return;
        setProfiles([]);
        setErrorInfo(
          formatReadinessAdminError(
            err,
            `Failed to load ${isVacancy ? "vacancy" : "role"} profiles.`,
          ),
        );
      } finally {
        if (active && seq === requestSeqRef.current) setIsLoading(false);
      }
    };
    void run();
    return () => {
      active = false;
    };
  }, [profileType, statusFilter, domainFilter, careerLevelFilter, isVacancy]);

  const filteredProfiles = useMemo(() => {
    const q = searchInput.trim().toLowerCase();
    if (!q) return profiles;
    return profiles.filter((p) =>
      [
        p.role_name,
        p.primary_observed_title,
        p.role_id,
        p.vacancy_id,
        p.industry_profile_id,
        p.career_level,
      ]
        .filter(Boolean)
        .some((field) => String(field).toLowerCase().includes(q)),
    );
  }, [profiles, searchInput]);

  const startIdx = (page - 1) * pageSize;
  const pageRows = filteredProfiles.slice(startIdx, startIdx + pageSize);
  const hasNextPage = startIdx + pageSize < filteredProfiles.length;

  const hasActiveFilters = Boolean(
    statusFilter !== "PUBLISHED" || domainFilter || careerLevelFilter || searchInput,
  );

  const handleResetFilters = () => {
    setStatusFilter("PUBLISHED");
    setDomainFilter("");
    setCareerLevelFilter("");
    setSearchInput("");
    setPage(1);
  };

  const handleConfirmPublication = async () => {
    if (!pendingPublication || updatingPublication) return;
    const { profile, action } = pendingPublication;
    if (!profile.source_profile_id) return;

    setUpdatingPublication(true);
    setPublicationFeedback(null);
    const label = profile.role_name || profile.primary_observed_title || "Selected profile";
    try {
      const updated = await updateAdminIndustryProfilePublication(
        profile.source_profile_id,
        action,
      );
      setPendingPublication(null);
      setPublicationFeedback({
        type: "success",
        message:
          action === "unpublish"
            ? `${label} was unpublished in Job Market Intelligence (C01) and excluded from readiness eligibility.`
            : `${label} (${updated.profile_version}) was published in Job Market Intelligence (C01) and is now eligible for synchronisation.`,
      });
      await loadProfiles();
      if (selectedProfile?.industry_profile_id === profile.industry_profile_id) {
        setSelectedProfile(null);
      } else {
        setDrawerRefreshToken((n) => n + 1);
      }
    } catch (err) {
      const formatted = formatReadinessAdminError(
        err,
        `Failed to ${action} profile status in Job Market Intelligence (C01).`,
      );
      setPendingPublication(null);
      setPublicationFeedback({
        type: "error",
        message: `${formatted.title}: ${formatted.message}`,
      });
    } finally {
      setUpdatingPublication(false);
    }
  };

  // Career Level is kept strictly as column 2 rather than merged with profile type
  const columns: DataTableColumn<IndustryProfileItem>[] = [
    {
      key: "profile",
      header: isVacancy ? "Vacancy Profile" : "Role Profile",
      widthClassName: "w-[215px]",
      cellClassName: "max-w-[215px]",
      render: (item) => {
        const displayName =
          item.role_name || item.primary_observed_title || "Untitled Profile";
        return (
          <div className="min-w-0 max-w-[200px]">
            <p className="truncate font-semibold text-[#141413]" title={displayName}>
              {displayName}
            </p>
            {item.primary_observed_title && item.primary_observed_title !== displayName && (
              <p
                className="mt-0.5 truncate text-[11px] text-[#6b6979]"
                title={item.primary_observed_title}
              >
                {item.primary_observed_title}
              </p>
            )}
          </div>
        );
      },
    },
    {
      key: "career_level",
      header: "Career Level",
      widthClassName: "w-[115px]",
      cellClassName: "max-w-[115px]",
      render: (item) => (
        <span
          className="block truncate text-xs font-medium text-[#141413]"
          title={formatCareerLevel(item.career_level)}
        >
          {formatCareerLevel(item.career_level)}
        </span>
      ),
    },
    {
      key: "domain",
      header: "Domain",
      widthClassName: "w-[145px]",
      cellClassName: "max-w-[145px]",
      render: (item) => {
        const domainLabel =
          item.domain_name ||
          (item.domain_id ? domainMap.get(item.domain_id) : undefined) ||
          item.domain ||
          item.domain_id ||
          "—";
        return (
          <span className="block truncate text-xs text-[#6b6979]" title={domainLabel}>
            {domainLabel}
          </span>
        );
      },
    },
    {
      key: "latest_version",
      header: "Version",
      widthClassName: "w-[95px]",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <span className="font-mono text-xs font-semibold text-[#141413]">
          {formatProfileVersion(item.profile_version)}
        </span>
      ),
    },
    {
      key: "publication_status",
      header: "Status",
      widthClassName: "w-[115px]",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <StatusBadge
          status={item.profile_status || "UNKNOWN"}
          label={item.profile_status === "DRAFT" ? "UNPUBLISHED" : undefined}
          dot
        />
      ),
    },
    {
      key: "eligibility",
      header: "Eligibility",
      widthClassName: "w-[100px]",
      cellClassName: "whitespace-nowrap",
      render: (item) => {
        const eligible =
          item.is_eligible_for_readiness !== undefined
            ? item.is_eligible_for_readiness
            : (item.profile_status ?? "").toUpperCase() === "PUBLISHED";
        return (
          <StatusBadge
            tone={eligible ? "success" : "warning"}
            label={eligible ? "Eligible" : "Ineligible"}
          />
        );
      },
    },
    {
      key: "published_date",
      header: "Updated",
      widthClassName: "w-[100px]",
      cellClassName: "whitespace-nowrap text-xs text-[#6b6979]",
      render: (item) => formatDate(item.published_at ?? item.source_created_at ?? item.received_at),
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      widthClassName: "w-[185px]",
      cellClassName: "whitespace-nowrap",
      render: (item) => {
        const isPublished = (item.profile_status ?? "").toUpperCase() === "PUBLISHED";
        const action: "publish" | "unpublish" = isPublished ? "unpublish" : "publish";
        return (
          <div className="inline-flex items-center justify-end gap-1.5">
            <Button
              type="button"
              variant="secondary"
              size="sm"
              disabled={!item.source_profile_id || updatingPublication}
              onClick={(e) => {
                e.stopPropagation();
                setPendingPublication({ profile: item, action });
              }}
            >
              {isPublished ? "Unpublish" : "Publish"}
            </Button>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              leftIcon={<Eye className="size-3.5" aria-hidden="true" />}
              onClick={(e) => {
                e.stopPropagation();
                setSelectedProfile(item);
              }}
            >
              Inspect
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Readiness Engine"
        breadcrumbs={[
          { label: "Admin", href: "/admin" },
          { label: "Readiness Engine", href: "/admin/readiness" },
          { label: catalogueLabel },
        ]}
        title={
          isVacancy ? (
            <>
              Vacancy Profile <em className="text-[#5b3df5]">Catalogue</em>
            </>
          ) : (
            <>
              Role Profile <em className="text-[#5b3df5]">Catalogue</em>
            </>
          )
        }
        description={
          isVacancy
            ? "Latest assessment snapshots for published company vacancies managed by Job Market Intelligence (C01) and imported into Career Readiness Engine (C03)."
            : "Latest assessment snapshots for published industry role profiles managed by Job Market Intelligence (C01) and imported into Career Readiness Engine (C03)."
        }
        actions={
          <>
            <Link
              href={siblingHref}
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <ArrowRightLeft className="size-3.5" aria-hidden="true" />
              <span>{siblingLabel}</span>
            </Link>
            <Link
              href="/admin/readiness/sync"
              className={buttonClasses({ variant: "secondary", size: "sm" })}
            >
              <RefreshCw className="size-3.5" aria-hidden="true" />
              <span>Synchronise Profiles</span>
            </Link>
            <Button
              type="button"
              variant="secondary"
              size="sm"
              onClick={() => void loadProfiles()}
              disabled={isLoading}
              leftIcon={
                <RotateCcw
                  className={`size-3.5 ${isLoading ? "animate-spin" : ""}`}
                  aria-hidden="true"
                />
              }
            >
              Refresh
            </Button>
          </>
        }
      />

      {publicationFeedback && (
        <div
          className={`flex flex-wrap items-center justify-between gap-2 rounded-xl border px-4 py-3 text-xs ${
            publicationFeedback.type === "success"
              ? "border-[#cce4d8] bg-[#f4fbf7] text-[#1f6246]"
              : "border-[#f3c5ca] bg-[#fff5f6] text-[#8f2631]"
          }`}
        >
          <div className="flex items-center gap-2">
            {publicationFeedback.type === "success" ? (
              <CheckCircle2 className="size-4 shrink-0" aria-hidden="true" />
            ) : (
              <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
            )}
            <span>{publicationFeedback.message}</span>
          </div>
          <button
            type="button"
            onClick={() => setPublicationFeedback(null)}
            className="text-[11px] font-semibold underline"
          >
            Dismiss
          </button>
        </div>
      )}

      {errorInfo?.requiresRelogin && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#f3c5ca] bg-[#fff5f6] px-4 py-3 text-xs text-[#8f2631]">
          <div className="flex items-center gap-2">
            <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
            <span>
              <strong className="font-semibold">{errorInfo.title}:</strong> {errorInfo.message}
            </span>
          </div>
          <Link href={`/login?next=${currentPath}`} className="font-semibold underline">
            Sign in again
          </Link>
        </div>
      )}

      <DataTable
        columns={columns}
        rows={pageRows}
        getRowKey={(item) => item.industry_profile_id}
        isLoading={isLoading}
        loadingMessage={`Loading ${isVacancy ? "vacancy" : "role"} profiles...`}
        error={errorInfo ? `${errorInfo.title}: ${errorInfo.message}` : null}
        errorTitle={`Failed to Load ${catalogueLabel}`}
        onRetry={() => void loadProfiles()}
        emptyTitle={`No ${statusFilter.toLowerCase()} ${isVacancy ? "vacancy" : "role"} profiles available`}
        emptyDescription="Only latest versions of synchronised profiles matching these filters are displayed. Run profile synchronisation or adjust status filters."
        emptyAction={
          hasActiveFilters ? (
            <Button type="button" variant="secondary" size="sm" onClick={handleResetFilters}>
              Reset filters
            </Button>
          ) : undefined
        }
        onRowClick={(item) => setSelectedProfile(item)}
        selectedRowKey={selectedProfile?.industry_profile_id ?? null}
        toolbar={
          <FilterBar
            hasActiveFilters={hasActiveFilters}
            onReset={handleResetFilters}
            resetLabel="Reset filters"
          >
            <SearchInput
              value={searchInput}
              onChange={(val) => {
                setSearchInput(val);
                setPage(1);
              }}
              placeholder={`Filter ${isVacancy ? "vacancy" : "role"} profiles by title or ID...`}
              ariaLabel={`Filter loaded ${isVacancy ? "vacancy" : "role"} profiles`}
            />
            <SelectFilter
              value={statusFilter}
              onChange={(val) => setStatusFilter(val as IndustryProfileStatus)}
              options={STATUS_OPTIONS}
              ariaLabel="Filter by publication status"
            />
            <SelectFilter
              value={domainFilter}
              onChange={(val) => setDomainFilter(val)}
              options={domainOptions}
              ariaLabel="Filter by domain"
            />
            <SelectFilter
              value={careerLevelFilter}
              onChange={(val) => setCareerLevelFilter(val)}
              options={CAREER_LEVEL_OPTIONS}
              ariaLabel="Filter by career level"
            />
          </FilterBar>
        }
        footer={
          <Pagination
            page={page}
            pageSize={pageSize}
            totalCount={filteredProfiles.length}
            itemCount={pageRows.length}
            hasNextPage={hasNextPage}
            isLoading={isLoading}
            itemLabel={isVacancy ? "vacancy profiles" : "role profiles"}
            onPageChange={setPage}
            onPageSizeChange={(nextSize) => {
              setPageSize(nextSize);
              setPage(1);
            }}
          />
        }
      />

      <ReadinessProfileDetailDrawer
        profile={selectedProfile}
        domainMap={domainMap}
        onClose={() => setSelectedProfile(null)}
        onRequestPublicationChange={(profile, action) =>
          setPendingPublication({ profile, action })
        }
        isUpdatingPublication={updatingPublication}
        refreshToken={drawerRefreshToken}
      />

      <ConfirmationModal
        open={pendingPublication !== null}
        title={
          pendingPublication?.action === "unpublish"
            ? "Unpublish Industry Profile"
            : "Publish Industry Profile"
        }
        description={
          pendingPublication?.action === "unpublish"
            ? `Unpublishing "${pendingPublication.profile.role_name || pendingPublication.profile.primary_observed_title}" moves this version in Job Market Intelligence (C01) to Unpublished (Draft). It will immediately be excluded from Career Readiness Engine (C03) eligibility and synchronisation without deleting historical snapshots.`
            : `Publishing "${pendingPublication?.profile.role_name || pendingPublication?.profile.primary_observed_title}" (${formatProfileVersion(pendingPublication?.profile.profile_version)}) marks this version as Published in Job Market Intelligence (C01) so it becomes eligible for Career Readiness Engine (C03) synchronisation.`
        }
        confirmLabel={
          pendingPublication?.action === "unpublish" ? "Confirm Unpublish" : "Confirm Publish"
        }
        variant={pendingPublication?.action === "unpublish" ? "destructive" : "default"}
        isLoading={updatingPublication}
        onConfirm={() => void handleConfirmPublication()}
        onCancel={() => {
          if (!updatingPublication) setPendingPublication(null);
        }}
      />
    </div>
  );
}
