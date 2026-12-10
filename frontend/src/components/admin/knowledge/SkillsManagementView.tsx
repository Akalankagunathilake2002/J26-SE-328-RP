"use client";

import { useCallback, useMemo, useState } from "react";
import { Archive, Eye, Pencil, RotateCcw } from "lucide-react";

import {
  fetchSsksSkillsPage,
  retireSsksSkill,
  type DomainItem,
  type KnowledgeSourceItem,
  type PaginatedListResult,
  type SkillItem,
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
import { SkillDetailDrawer } from "./SkillDetailDrawer";
import {
  ENTITY_STATUS_OPTIONS,
  SKILL_NATURE_OPTIONS,
  SKILL_TYPE_OPTIONS,
  buildSourcesMap,
  extractSsksErrorMessage,
  formatSkillNature,
  formatSkillType,
} from "./knowledgeHelpers";
import { usePaginatedCatalogue } from "./usePaginatedCatalogue";

interface SkillFilters {
  status: string;
  skill_type: string;
  skill_nature: string;
  domain_id: string;
}

const INITIAL_FILTERS: SkillFilters = {
  status: "",
  skill_type: "",
  skill_nature: "",
  domain_id: "",
};

export interface SkillsManagementViewProps {
  initialPage?: PaginatedListResult<SkillItem>;
  initialDomains?: DomainItem[];
  initialSources?: KnowledgeSourceItem[];
  initialError?: string | null;
}

export function SkillsManagementView({
  initialPage,
  initialDomains = [],
  initialSources = [],
  initialError = null,
}: SkillsManagementViewProps) {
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
      filters: SkillFilters;
    }) =>
      fetchSsksSkillsPage({
        limit,
        offset,
        search,
        status: filters.status || undefined,
        skill_type: filters.skill_type || undefined,
        skill_nature: filters.skill_nature || undefined,
        domain_id: filters.domain_id || undefined,
      }),
    [],
  );

  const catalogue = usePaginatedCatalogue<SkillItem, SkillFilters>({
    initialPage,
    initialError,
    initialFilters: INITIAL_FILTERS,
    fetcher,
    errorFallback: "Failed to load canonical skills from SSKS.",
  });

  const [selectedSkill, setSelectedSkill] = useState<SkillItem | null>(null);
  const [drawerEditMode, setDrawerEditMode] = useState(false);
  const [retireTarget, setRetireTarget] = useState<SkillItem | null>(null);
  const [isRetiring, setIsRetiring] = useState(false);
  const [retireError, setRetireError] = useState<string | null>(null);
  const [banner, setBanner] = useState<{ type: "success" | "error"; message: string } | null>(null);

  const hasActiveFilters = Boolean(
    catalogue.searchInput ||
      catalogue.filters.status ||
      catalogue.filters.skill_type ||
      catalogue.filters.skill_nature ||
      catalogue.filters.domain_id,
  );

  const handleConfirmRetire = async () => {
    if (!retireTarget || isRetiring) return;
    setIsRetiring(true);
    setRetireError(null);
    try {
      const retired = await retireSsksSkill(retireTarget.skill_id);
      catalogue.updateItemInPlace((s) => s.skill_id === retired.skill_id, retired);
      if (selectedSkill?.skill_id === retired.skill_id) {
        setSelectedSkill(retired);
        setDrawerEditMode(false);
      }
      setBanner({
        type: "success",
        message: `Retired canonical skill "${retired.preferred_name}" (${retired.skill_id}). Historical references remain preserved.`,
      });
      setRetireTarget(null);
      catalogue.refresh();
    } catch (err) {
      setRetireError(extractSsksErrorMessage(err, "Failed to retire skill."));
    } finally {
      setIsRetiring(false);
    }
  };

  const columns: DataTableColumn<SkillItem>[] = [
    {
      key: "preferred_name",
      header: "Skill",
      widthClassName: "w-[220px]",
      cellClassName: "max-w-[220px]",
      render: (skill) => (
        <div className="min-w-0 max-w-[210px]">
          <p className="truncate font-semibold text-[#141413]" title={skill.preferred_name}>
            {skill.preferred_name}
          </p>
          <p
            className="mt-0.5 truncate text-xs text-[#6b6979]"
            title={skill.description?.trim() || "No description recorded"}
          >
            {skill.description?.trim() || "No description recorded"}
          </p>
        </div>
      ),
    },
    {
      key: "skill_id",
      header: "Skill ID",
      widthClassName: "w-[132px]",
      headerClassName: "whitespace-nowrap",
      cellClassName: "whitespace-nowrap",
      render: (skill) => (
        <span className="inline-flex shrink-0 whitespace-nowrap rounded-md border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-0.5 font-mono text-xs font-semibold text-[#4a4752]">
          {skill.skill_id}
        </span>
      ),
    },
    {
      key: "category",
      header: "Classification",
      cellClassName: "max-w-[175px]",
      render: (skill) => (
        <div className="min-w-0 max-w-[165px] text-xs">
          <p className="truncate font-semibold text-[#1d1b24]" title={formatSkillType(skill.skill_type)}>
            {formatSkillType(skill.skill_type)}
          </p>
          <p className="mt-0.5 truncate text-[#6b6979]">
            {formatSkillNature(skill.skill_nature)}
          </p>
        </div>
      ),
    },
    {
      key: "status",
      header: "Status",
      cellClassName: "whitespace-nowrap",
      render: (skill) => <StatusBadge status={skill.status} dot />,
    },
    {
      key: "actions",
      header: "Actions",
      align: "right",
      cellClassName: "whitespace-nowrap",
      render: (skill) => {
        const isRetired = (skill.status ?? "").toUpperCase() === "RETIRED";
        return (
          <div
            className="inline-flex shrink-0 items-center justify-end gap-1 whitespace-nowrap"
            onClick={(e) => e.stopPropagation()}
          >
            <Button
              variant="ghost"
              size="sm"
              className="px-2.5"
              aria-label={`View details for ${skill.preferred_name}`}
              onClick={() => {
                setDrawerEditMode(false);
                setSelectedSkill(skill);
              }}
              leftIcon={<Eye className="size-3.5" aria-hidden="true" />}
            >
              Details
            </Button>
            <Button
              variant="secondary"
              size="sm"
              className="px-2.5"
              aria-label={`Edit ${skill.preferred_name}`}
              onClick={() => {
                setDrawerEditMode(true);
                setSelectedSkill(skill);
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
              aria-label={`Retire ${skill.preferred_name}`}
              title={isRetired ? "Skill is already retired" : "Retire skill"}
              onClick={() => {
                setRetireError(null);
                setRetireTarget(skill);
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
            Canonical <em className="text-[#5b3df5]">Skills</em>
          </>
        }
        description="Browse, filter, inspect, edit, and safely retire canonical SSKS skills with server-side pagination."
        breadcrumbs={[
          { label: "Control Centre", href: "/admin" },
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Skills" },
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
        getRowKey={(skill) => skill.skill_id}
        selectedRowKey={selectedSkill?.skill_id ?? null}
        onRowClick={(skill) => {
          setDrawerEditMode(false);
          setSelectedSkill(skill);
        }}
        isLoading={catalogue.isLoading}
        loadingMessage="Loading canonical skills…"
        loadingRows={catalogue.pageSize}
        error={catalogue.error}
        errorTitle="Unable to load canonical skills"
        onRetry={catalogue.refresh}
        emptyTitle={hasActiveFilters ? "No matching skills found" : "No canonical skills found"}
        emptyDescription={
          hasActiveFilters
            ? "No canonical skills match the active search or filter criteria."
            : "The SSKS skills catalogue returned no records."
        }
        emptyAction={
          hasActiveFilters ? (
            <Button variant="secondary" size="sm" onClick={catalogue.resetAllFilters}>
              Clear filters
            </Button>
          ) : undefined
        }
        caption="Canonical skills catalogue"
        toolbar={
          <FilterBar
            searchValue={catalogue.searchInput}
            onSearchChange={catalogue.setSearchInput}
            searchPlaceholder="Search by skill name or ID (e.g. SK-000001)…"
            searchAriaLabel="Search canonical skills"
            hasActiveFilters={hasActiveFilters}
            onReset={catalogue.resetAllFilters}
          >
            <SelectFilter
              ariaLabel="Filter by skill status"
              value={catalogue.filters.status}
              onChange={(val) => catalogue.updateFilter("status", val)}
              options={[
                { value: "", label: "All statuses" },
                ...ENTITY_STATUS_OPTIONS,
              ]}
            />
            <SelectFilter
              ariaLabel="Filter by skill type"
              value={catalogue.filters.skill_type}
              onChange={(val) => catalogue.updateFilter("skill_type", val)}
              options={[
                { value: "", label: "All skill types" },
                ...SKILL_TYPE_OPTIONS,
              ]}
            />
            <SelectFilter
              ariaLabel="Filter by skill nature"
              value={catalogue.filters.skill_nature}
              onChange={(val) => catalogue.updateFilter("skill_nature", val)}
              options={[
                { value: "", label: "All natures" },
                ...SKILL_NATURE_OPTIONS,
              ]}
            />
            <SelectFilter
              ariaLabel="Filter by domain"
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
              itemLabel="skills"
              onPageChange={catalogue.setPage}
              onPageSizeChange={catalogue.handlePageSizeChange}
            />
          )
        }
      />

      <SkillDetailDrawer
        skill={selectedSkill}
        initialEditMode={drawerEditMode}
        allDomains={initialDomains}
        sources={initialSources}
        sourcesMap={sourcesMap}
        onClose={() => setSelectedSkill(null)}
        onUpdated={(updated) => {
          setSelectedSkill(updated);
          catalogue.updateItemInPlace((s) => s.skill_id === updated.skill_id, updated);
          catalogue.refresh();
        }}
        onRequestRetire={(skill) => {
          setRetireError(null);
          setRetireTarget(skill);
        }}
      />

      <ConfirmationModal
        open={Boolean(retireTarget)}
        variant="destructive"
        title={
          retireTarget
            ? `Retire "${retireTarget.preferred_name}"?`
            : "Retire canonical skill?"
        }
        description={
          retireTarget ? (
            <div className="space-y-2">
              <p>
                This will mark canonical skill{" "}
                <span className="font-mono font-semibold text-[#1d1b24]">
                  {retireTarget.skill_id}
                </span>{" "}
                as <strong>RETIRED</strong>.
              </p>
              <p>
                Retired skills are excluded from active selection while all historical readiness analyses, student evidence, and graph links remain preserved.
              </p>
            </div>
          ) : (
            ""
          )
        }
        confirmLabel="Retire skill"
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
