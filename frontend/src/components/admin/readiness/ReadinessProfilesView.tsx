"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { AlertCircle, Eye, RefreshCw, RotateCcw } from "lucide-react";

import type { IndustryProfileItem, IndustryProfileStatus } from "@/lib/readinessApi";
import {
  fetchAdminIndustryProfiles,
  formatReadinessAdminError,
} from "@/lib/readinessAdminApi";
import type { DomainItem } from "@/lib/ssksApi";
import {
  Button,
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

export interface ReadinessProfilesViewProps {
  initialProfiles?: IndustryProfileItem[];
  initialDomains?: DomainItem[];
  initialError?: string | null;
}

const STATUS_OPTIONS = [
  { value: "PUBLISHED", label: "Published (Eligible)" },
  { value: "ARCHIVED", label: "Archived (Ineligible)" },
  { value: "DRAFT", label: "Draft (Ineligible)" },
];

const CAREER_LEVEL_OPTIONS = [
  { value: "", label: "All Career Levels" },
  { value: "INTERN", label: "INTERN" },
  { value: "TRAINEE", label: "TRAINEE" },
  { value: "JUNIOR", label: "JUNIOR" },
  { value: "MID_LEVEL", label: "MID_LEVEL" },
  { value: "SENIOR", label: "SENIOR" },
  { value: "LEAD", label: "LEAD" },
  { value: "PRINCIPAL", label: "PRINCIPAL" },
  { value: "EXECUTIVE", label: "EXECUTIVE" },
];

const VERSION_MODE_OPTIONS = [
  { value: "true", label: "Latest Version Only" },
  { value: "false", label: "All Stored Versions" },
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

export function ReadinessProfilesView({
  initialProfiles,
  initialDomains = [],
  initialError = null,
}: ReadinessProfilesViewProps) {
  const hasSeed = initialProfiles !== undefined;

  const [profiles, setProfiles] = useState<IndustryProfileItem[]>(initialProfiles ?? []);
  const [statusFilter, setStatusFilter] = useState<IndustryProfileStatus>("PUBLISHED");
  const [domainFilter, setDomainFilter] = useState("");
  const [careerLevelFilter, setCareerLevelFilter] = useState("");
  const [latestOnly, setLatestOnly] = useState("true");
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
      ? { title: "Failed to Load Role Profiles", message: initialError }
      : null,
  );
  const [selectedProfile, setSelectedProfile] = useState<IndustryProfileItem | null>(null);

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
        status: statusFilter,
        domain_id: domainFilter || undefined,
        career_level: careerLevelFilter || undefined,
        latest_only: latestOnly === "true",
      });
      if (seq !== requestSeqRef.current) return;
      setProfiles(rows);
      setPage(1);
    } catch (err) {
      if (seq !== requestSeqRef.current) return;
      setProfiles([]);
      setErrorInfo(formatReadinessAdminError(err, "Failed to load C03 industry profiles."));
    } finally {
      if (seq === requestSeqRef.current) setIsLoading(false);
    }
  }, [statusFilter, domainFilter, careerLevelFilter, latestOnly]);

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
          status: statusFilter,
          domain_id: domainFilter || undefined,
          career_level: careerLevelFilter || undefined,
          latest_only: latestOnly === "true",
        });
        if (!active || seq !== requestSeqRef.current) return;
        setProfiles(rows);
        setPage(1);
      } catch (err) {
        if (!active || seq !== requestSeqRef.current) return;
        setProfiles([]);
        setErrorInfo(formatReadinessAdminError(err, "Failed to load C03 industry profiles."));
      } finally {
        if (active && seq === requestSeqRef.current) setIsLoading(false);
      }
    };
    void run();
    return () => {
      active = false;
    };
  }, [statusFilter, domainFilter, careerLevelFilter, latestOnly]);

  const filteredProfiles = useMemo(() => {
    const q = searchInput.trim().toLowerCase();
    if (!q) return profiles;
    return profiles.filter((p) =>
      [p.role_name, p.primary_observed_title, p.role_id, p.industry_profile_id, p.career_level]
        .filter(Boolean)
        .some((field) => String(field).toLowerCase().includes(q)),
    );
  }, [profiles, searchInput]);

  const startIdx = (page - 1) * pageSize;
  const pageRows = filteredProfiles.slice(startIdx, startIdx + pageSize);
  const hasNextPage = startIdx + pageSize < filteredProfiles.length;

  const hasActiveFilters = Boolean(
    statusFilter !== "PUBLISHED" ||
      domainFilter ||
      careerLevelFilter ||
      latestOnly !== "true" ||
      searchInput,
  );

  const handleResetFilters = () => {
    setStatusFilter("PUBLISHED");
    setDomainFilter("");
    setCareerLevelFilter("");
    setLatestOnly("true");
    setSearchInput("");
    setPage(1);
  };

  const columns: DataTableColumn<IndustryProfileItem>[] = [
    {
      key: "role",
      header: "Role Profile",
      widthClassName: "w-[230px]",
      cellClassName: "max-w-[230px]",
      render: (item) => {
        const refId = item.role_id || item.source_profile_id || item.industry_profile_id;
        return (
          <div className="min-w-0 max-w-[220px]">
            <p className="truncate font-semibold text-[#141413]" title={item.role_name}>
              {item.role_name}
            </p>
            <div className="mt-0.5 flex items-center gap-1.5">
              <span
                className="truncate font-mono text-[11px] text-[#6b6979]"
                title={refId}
              >
                {refId}
              </span>
              <span className="inline-flex shrink-0 rounded border border-[#ddd2ff] bg-[#f7f5ff] px-1.5 py-0.2 text-[10px] font-semibold uppercase text-[#4a2fd0]">
                {item.profile_type || "ROLE"}
              </span>
            </div>
          </div>
        );
      },
    },
    {
      key: "domain_level",
      header: "Domain & Level",
      cellClassName: "max-w-[180px]",
      render: (item) => {
        const domainLabel =
          item.domain_name ||
          (item.domain_id ? domainMap.get(item.domain_id) : undefined) ||
          item.domain ||
          item.domain_id ||
          "—";
        return (
          <div className="min-w-0 max-w-[170px] text-xs">
            <p className="truncate font-medium text-[#141413]" title={domainLabel}>
              {domainLabel}
            </p>
            <p className="mt-0.5 truncate text-[11px] text-[#6b6979]">
              {item.career_level || "Level unspecified"}
            </p>
          </div>
        );
      },
    },
    {
      key: "version",
      header: "Version & Published",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
        <div className="text-xs">
          <p className="font-mono font-semibold text-[#141413]">
            {item.profile_version ? `v${item.profile_version}` : "—"}
          </p>
          <p className="mt-0.5 text-[11px] text-[#6b6979]">{formatDate(item.published_at)}</p>
        </div>
      ),
    },
    {
      key: "eligibility",
      header: "Status & Eligibility",
      cellClassName: "whitespace-nowrap",
      render: (item) => {
        const eligible = (item.profile_status ?? "").toUpperCase() === "PUBLISHED";
        return (
          <div className="inline-flex items-center gap-1.5 whitespace-nowrap">
            <StatusBadge status={item.profile_status || "UNKNOWN"} dot />
            <StatusBadge
              tone={eligible ? "success" : "warning"}
              label={eligible ? "Eligible" : "Ineligible"}
            />
          </div>
        );
      },
    },
    {
      key: "actions",
      header: "Action",
      align: "right",
      cellClassName: "whitespace-nowrap",
      render: (item) => (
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
      ),
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Readiness Engine"
        breadcrumbs={[
          { label: "Admin", href: "/admin" },
          { label: "Readiness Engine", href: "/admin/readiness" },
          { label: "Role Profiles" },
        ]}
        title={
          <>
            Industry Role Profile <em className="text-[#5b3df5]">Catalogue</em>
          </>
        }
        description="Read-only catalogue of C03-synchronised industry role and vacancy snapshots filtered against live C01 publication eligibility."
        actions={
          <>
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

      {errorInfo?.requiresRelogin && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-[#f3c5ca] bg-[#fff5f6] px-4 py-3 text-xs text-[#8f2631]">
          <div className="flex items-center gap-2">
            <AlertCircle className="size-4 shrink-0" aria-hidden="true" />
            <span>
              <strong className="font-semibold">{errorInfo.title}:</strong> {errorInfo.message}
            </span>
          </div>
          <Link href="/login?next=/admin/readiness/profiles" className="font-semibold underline">
            Sign in again
          </Link>
        </div>
      )}

      <DataTable
        columns={columns}
        rows={pageRows}
        getRowKey={(item) => item.industry_profile_id}
        isLoading={isLoading}
        loadingMessage="Loading C03 industry profiles..."
        error={errorInfo ? `${errorInfo.title}: ${errorInfo.message}` : null}
        errorTitle="Failed to Load Role Profiles"
        onRetry={() => void loadProfiles()}
        emptyTitle={`No ${statusFilter.toLowerCase()} role profiles synchronized in C03`}
        emptyDescription="Only C01 profiles that have been synchronised into C03 snapshots appear here. Run manual synchronisation or adjust status filters."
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
              placeholder="Filter loaded snapshots by title or ID..."
              ariaLabel="Filter loaded role profiles"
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
            <SelectFilter
              value={latestOnly}
              onChange={(val) => setLatestOnly(val)}
              options={VERSION_MODE_OPTIONS}
              ariaLabel="Version mode"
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
            itemLabel="role profiles"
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
      />
    </div>
  );
}
