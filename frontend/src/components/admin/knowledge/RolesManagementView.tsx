"use client";

import { useCallback, useMemo, useState } from "react";
import { Archive, Eye, Pencil, RotateCcw } from "lucide-react";

import {
  fetchSsksRolesPage,
  retireSsksRole,
  type DomainItem,
  type KnowledgeSourceItem,
  type PaginatedListResult,
  type RoleItem,
} from "@/lib/ssksApi";
import {
  Button,
  ConfirmationModal,
  DataTable,
  FilterBar,
  PageHeader,
  Pagination,
  SelectFilter,
  StatusBadge,
  type DataTableColumn,
} from "@/components/admin/ui";
import { RoleDetailDrawer } from "./RoleDetailDrawer";
import {
  ENTITY_STATUS_OPTIONS,
  buildDomainsMap,
  buildSourcesMap,
  extractSsksErrorMessage,
} from "./knowledgeHelpers";
import { usePaginatedCatalogue } from "./usePaginatedCatalogue";

interface RoleFilters {
  status: string;
  domain_id: string;
}

const INITIAL_FILTERS: RoleFilters = {
  status: "",
  domain_id: "",
};

export interface RolesManagementViewProps {
  initialPage?: PaginatedListResult<RoleItem>;
  initialDomains?: DomainItem[];
  initialSources?: KnowledgeSourceItem[];
  initialError?: string | null;
}

export function RolesManagementView({
  initialPage,
  initialDomains = [],
  initialSources = [],
  initialError = null,
}: RolesManagementViewProps) {
  const domainsMap = useMemo(() => buildDomainsMap(initialDomains), [initialDomains]);
  const sourcesMap = useMemo(() => buildSourcesMap(initialSources), [initialSources]);

  const fetcher = useCallback(
    ({
      limit,
      offset,
      search,
      filters,
    }: {
      limit: number;
      offset: number;
      search?: string;
      filters: RoleFilters;
    }) =>
      fetchSsksRolesPage({
        limit,
        offset,
        search,
        status: filters.status || undefined,
        domain_id: filters.domain_id || undefined,
      }),
    [],
  );

  const catalogue = usePaginatedCatalogue<RoleItem, RoleFilters>({
    initialPage,
    initialError,
    initialFilters: INITIAL_FILTERS,
    fetcher,
    errorFallback: "Failed to load canonical roles from SSKS.",
  });

  const [selectedRole, setSelectedRole] = useState<RoleItem | null>(null);
  const [drawerEditMode, setDrawerEditMode] = useState(false);
  const [retireTarget, setRetireTarget] = useState<RoleItem | null>(null);
  const [isRetiring, setIsRetiring] = useState(false);
  const [retireError, setRetireError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ type: "success" | "error"; message: string } | null>(null);

  const hasActiveFilters = Boolean(
    catalogue.searchInput || catalogue.filters.status || catalogue.filters.domain_id,
  );

  const handleConfirmRetire = async () => {
    if (!retireTarget || isRetiring) return;
    setIsRetiring(true);
    setRetireError(null);
    try {
      const retired = await retireSsksRole(retireTarget.role_id);
      catalogue.updateItemInPlace((r) => r.role_id === retired.role_id, retired);
      if (selectedRole?.role_id === retired.role_id) {
        setSelectedRole(retired);
        setDrawerEditMode(false);
      }
      setBanner({
        type: "success",
        message: `Retired canonical role "${retired.preferred_name}" (${retired.role_id}). Historical references remain preserved.`,
      });
      setRetireTarget(null);
      catalogue.refresh();
    } catch (err) {
      setRetireError(extractSsksErrorMessage(err, "Failed to retire role."));
    } finally {
      setIsRetiring(false);
    }
  };

  const columns: DataTableColumn<RoleItem>[] = [
    {
      key: "preferred_name",
      header: "Role",
      widthClassName: "w-[220px]",
      cellClassName: "max-w-[220px]",
      render: (role) => (
        <div className="min-w-0 max-w-[210px]">
          <p className="truncate font-semibold text-[#141413]" title={role.preferred_name}>
            {role.preferred_name}
          </p>
          <p
            className="mt-0.5 truncate text-xs text-[#6b6979]"
            title={role.description?.trim() || "No description recorded"}
          >
            {role.description?.trim() || "No description recorded"}
          </p>
        </div>
      ),
    },
    {
      key: "role_id",
      header: "Role ID",
      widthClassName: "w-[132px]",
      headerClassName: "whitespace-nowrap",
      cellClassName: "whitespace-nowrap",
      render: (role) => (
        <span className="inline-flex shrink-0 whitespace-nowrap rounded-md border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-0.5 font-mono text-xs font-semibold text-[#4a4752]">
          {role.role_id}
        </span>
      ),
    },
    {
      key: "domain",
      header: "Domain",
      cellClassName: "max-w-[180px]",
      render: (role) => {
        const domain = role.domain_id ? domainsMap.get(role.domain_id) : undefined;
        if (domain) {
          return (
            <div className="min-w-0 max-w-[170px] text-xs">
              <p className="truncate font-semibold text-[#1d1b24]" title={domain.name}>
                {domain.name}
              </p>
              <p className="mt-0.5 truncate font-mono text-[#6b6979]">{domain.code}</p>
            </div>
          );
        }
        if (role.domain_id) {
          return (
            <span className="whitespace-nowrap font-mono text-xs font-medium text-[#4a4752]">
              {role.domain_id}
            </span>
          );
        }
        return <span className="text-xs italic text-[#8a877f]">Unassigned</span>;
      },
    },
    {
      key: "status",
      header: "Status",
      cellClassName: "whitespace-nowrap",
      render: (role) => <StatusBadge status={role.status} dot />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      cellClassName: "whitespace-nowrap",
      render: (role) => {
        const isRetired = (role.status ?? "").toUpperCase() === "RETIRED";
        return (
          <div
            className="inline-flex shrink-0 items-center justify-end gap-1 whitespace-nowrap"
            onClick={(e) => e.stopPropagation()}
          >
            <Button
              variant="ghost"
              size="sm"
              className="px-2.5"
              aria-label={`View details for ${role.preferred_name}`}
              onClick={() => {
                setDrawerEditMode(false);
                setSelectedRole(role);
              }}
              leftIcon={<Eye className="size-3.5" aria-hidden="true" />}
            >
              Details
            </Button>
            <Button
              variant="secondary"
              size="sm"
              className="px-2.5"
              aria-label={`Edit ${role.preferred_name}`}
              onClick={() => {
                setDrawerEditMode(true);
                setSelectedRole(role);
              }}
              leftIcon={<Pencil className="size-3.5" aria-hidden="true" />}
            >
              Edit
            </Button>
            <Button
              variant="dangerOutline"
              size="sm"
              className="px-2.5"
              disabled={isRetired}
              aria-label={`Retire ${role.preferred_name}`}
              title={isRetired ? "Role is already retired" : "Retire role"}
              onClick={() => {
                setRetireError(null);
                setRetireTarget(role);
              }}
              leftIcon={<Archive className="size-3.5" aria-hidden="true" />}
            >
              {isRetired ? "Retired" : "Retire"}
            </Button>
          </div>
        );
      },
    },
  ];

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Shared Knowledge"
        title={
          <>
            Canonical <em className="text-[#5b3df5]">Roles</em>
          </>
        }
        description="Browse, filter, inspect, edit, and safely retire canonical SSKS career roles with single-domain governance."
        breadcrumbs={[
          { label: "Control Centre", href: "/admin" },
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Roles" },
        ]}
        actions={
          <Button
            variant="secondary"
            size="md"
            disabled={catalogue.isLoading}
            onClick={catalogue.refresh}
            leftIcon={<RotateCcw className="size-4" aria-hidden="true" />}
          >
            Refresh
          </Button>
        }
      />

      {banner && (
        <div
          role={banner.type === "error" ? "alert" : "status"}
          className={`flex items-center justify-between gap-3 rounded-[14px] border px-4 py-3 text-sm font-medium ${
            banner.type === "success"
              ? "border-[#bfe8cb] bg-[#dcf5e3]/75 text-[#14592f]"
              : "border-[#efc2c2] bg-[#fff5f5] text-[#842a2a]"
          }`}
        >
          <span>{banner.message}</span>
          <button
            type="button"
            onClick={() => setBanner(null)}
            className="text-xs font-semibold underline underline-offset-2"
          >
            Dismiss
          </button>
        </div>
      )}

      <DataTable
        columns={columns}
        rows={catalogue.items}
        getRowKey={(role) => role.role_id}
        selectedRowKey={selectedRole?.role_id ?? null}
        onRowClick={(role) => {
          setDrawerEditMode(false);
          setSelectedRole(role);
        }}
        isLoading={catalogue.isLoading}
        loadingMessage="Loading canonical roles…"
        loadingRows={catalogue.pageSize}
        error={catalogue.error}
        errorTitle="Unable to load canonical roles"
        onRetry={catalogue.refresh}
        emptyTitle={hasActiveFilters ? "No matching roles found" : "No canonical roles found"}
        emptyDescription={
          hasActiveFilters
            ? "No canonical roles match the active search or filter criteria."
            : "The SSKS roles catalogue returned no records."
        }
        emptyAction={
          hasActiveFilters ? (
            <Button variant="secondary" size="sm" onClick={catalogue.resetAllFilters}>
              Clear filters
            </Button>
          ) : undefined
        }
        caption="Canonical roles catalogue"
        toolbar={
          <FilterBar
            searchValue={catalogue.searchInput}
            onSearchChange={catalogue.setSearchInput}
            searchPlaceholder="Search by role name or ID (e.g. RL-000001)…"
            searchAriaLabel="Search canonical roles"
            hasActiveFilters={hasActiveFilters}
            onReset={catalogue.resetAllFilters}
          >
            <SelectFilter
              ariaLabel="Filter by role status"
              value={catalogue.filters.status}
              onChange={(val) => catalogue.updateFilter("status", val)}
              options={[
                { value: "", label: "All statuses" },
                ...ENTITY_STATUS_OPTIONS,
              ]}
            />
            <SelectFilter
              ariaLabel="Filter by role domain"
              value={catalogue.filters.domain_id}
              onChange={(val) => catalogue.updateFilter("domain_id", val)}
              options={[
                { value: "", label: "All domains" },
                ...initialDomains.map((d) => ({
                  value: d.domain_id,
                  label: `${d.name} (${d.code})`,
                })),
              ]}
            />
          </FilterBar>
        }
        footer={
          !catalogue.error && (
            <Pagination
              page={catalogue.page}
              pageSize={catalogue.pageSize}
              totalCount={catalogue.totalCount}
              itemCount={catalogue.items.length}
              hasNextPage={catalogue.hasNextPage}
              isLoading={catalogue.isLoading}
              itemLabel="roles"
              onPageChange={catalogue.setPage}
              onPageSizeChange={catalogue.handlePageSizeChange}
            />
          )
        }
      />

      <RoleDetailDrawer
        role={selectedRole}
        initialEditMode={drawerEditMode}
        domains={initialDomains}
        domainsMap={domainsMap}
        sources={initialSources}
        sourcesMap={sourcesMap}
        onClose={() => setSelectedRole(null)}
        onUpdated={(updated) => {
          setSelectedRole(updated);
          catalogue.updateItemInPlace((r) => r.role_id === updated.role_id, updated);
          catalogue.refresh();
        }}
        onRequestRetire={(role) => {
          setRetireError(null);
          setRetireTarget(role);
        }}
      />

      <ConfirmationModal
        open={Boolean(retireTarget)}
        variant="destructive"
        title={
          retireTarget
            ? `Retire "${retireTarget.preferred_name}"?`
            : "Retire canonical role?"
        }
        description={
          retireTarget ? (
            <div className="space-y-2">
              <p>
                This will mark canonical role{" "}
                <span className="font-mono font-semibold text-[#1d1b24]">
                  {retireTarget.role_id}
                </span>{" "}
                as <strong>RETIRED</strong>.
              </p>
              <p>
                Retired roles are excluded from active selection while historical readiness profiles, analyses, and audit records remain preserved.
              </p>
            </div>
          ) : (
            ""
          )
        }
        confirmLabel="Retire role"
        cancelLabel="Cancel"
        isLoading={isRetiring}
        disabled={isRetiring}
        error={retireError}
        onCancel={() => {
          if (!isRetiring) {
            setRetireError(null);
            setRetireTarget(null);
          }
        }}
        onConfirm={handleConfirmRetire}
      />
    </div>
  );
}
