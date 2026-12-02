"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertCircle,
  ArrowUpDown,
  BookOpen,
  ChevronLeft,
  ChevronRight,
  Edit3,
  Eye,
  Filter,
  Loader2,
  Plus,
  PowerOff,
  RotateCcw,
  Search,
} from "lucide-react";

import {
  fetchSsksDomains,
  fetchSsksRelationships,
  fetchSsksSkillAliases,
  fetchSsksSkillDomains,
  fetchSsksSkills,
  retireSsksSkill,
  type DomainItem,
  type SkillItem,
} from "@/lib/ssksApi";
import {
  ENTITY_STATUS_OPTIONS,
  PAGE_SIZE_OPTIONS,
  SKILL_NATURE_OPTIONS,
  SKILL_TYPE_OPTIONS,
  buildQuerySuffix,
  formatEnumLabel,
  formatKnowledgeError,
  getStatusBadgeClass,
  mapWithConcurrency,
  type KnowledgePageSize,
} from "./knowledgeHelpers";
import { KnowledgeWorkspaceNav } from "./KnowledgeWorkspaceNav";
import { SkillFormModal } from "./KnowledgeModals";
import { KnowledgeConfirmDialog } from "./KnowledgeConfirmDialog";

interface RowEnrichment {
  domains: DomainItem[];
  aliasCount: number | null;
}

type SortField = "skill_id" | "preferred_name" | "updated_at";

export interface SkillsManagerViewProps {
  initialDomains?: DomainItem[];
}

export function SkillsManagerView({ initialDomains = [] }: SkillsManagerViewProps) {
  const router = useRouter();
  const urlParams = useSearchParams();

  const initialPage = Math.max(1, Number(urlParams.get("page") || "1") || 1);
  const rawLimit = Number(urlParams.get("limit") || "10");
  const initialPageSize: KnowledgePageSize = PAGE_SIZE_OPTIONS.includes(rawLimit as KnowledgePageSize)
    ? (rawLimit as KnowledgePageSize)
    : 10;

  const [domains, setDomains] = useState<DomainItem[]>(initialDomains);
  const [searchInput, setSearchInput] = useState(urlParams.get("search") ?? "");
  const [debouncedSearch, setDebouncedSearch] = useState(urlParams.get("search") ?? "");
  const [statusFilter, setStatusFilter] = useState(urlParams.get("status") ?? "");
  const [typeFilter, setTypeFilter] = useState(urlParams.get("skill_type") ?? "");
  const [natureFilter, setNatureFilter] = useState(urlParams.get("skill_nature") ?? "");
  const [domainFilter, setDomainFilter] = useState(urlParams.get("domain_id") ?? "");
  const [pageSize, setPageSize] = useState<KnowledgePageSize>(initialPageSize);
  const [page, setPage] = useState(initialPage);
  const [sortField, setSortField] = useState<SortField>("skill_id");
  const [sortAsc, setSortAsc] = useState(true);

  const [skills, setSkills] = useState<SkillItem[]>([]);
  const [hasNextPage, setHasNextPage] = useState(false);
  const [enrichmentMap, setEnrichmentMap] = useState<Record<string, RowEnrichment>>({});
  const [isLoading, setIsLoading] = useState(true);
  const [errorInfo, setErrorInfo] = useState<{ title: string; message: string } | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [modalMode, setModalMode] = useState<"create" | "edit" | null>(null);
  const [editingSkill, setEditingSkill] = useState<SkillItem | null>(null);

  const [retireTarget, setRetireTarget] = useState<SkillItem | null>(null);
  const [retireWarning, setRetireWarning] = useState<string | null>(null);
  const [isRetiring, setIsRetiring] = useState(false);
  const [retireError, setRetireError] = useState<string | null>(null);

  const fetchSeqRef = useRef(0);

  // Sync domains if not provided by SSR.
  useEffect(() => {
    if (initialDomains.length === 0) {
      fetchSsksDomains().then(setDomains).catch(() => {});
    }
  }, [initialDomains.length]);

  // Debounce search text & reset pagination when typing a new query.
  useEffect(() => {
    const timer = setTimeout(() => {
      const cleaned = searchInput.trim();
      setDebouncedSearch((prev) => {
        if (prev !== cleaned) setPage(1);
        return cleaned;
      });
    }, 300);
    return () => clearTimeout(timer);
  }, [searchInput]);

  // Keep active query state in URL so navigating to/from a Skill Profile preserves filter context.
  const currentFilterQuery = useMemo(
    () =>
      buildQuerySuffix({
        search: debouncedSearch || undefined,
        status: statusFilter || undefined,
        skill_type: typeFilter || undefined,
        skill_nature: natureFilter || undefined,
        domain_id: domainFilter || undefined,
        limit: pageSize !== 10 ? pageSize : undefined,
        page: page > 1 ? page : undefined,
      }),
    [debouncedSearch, statusFilter, typeFilter, natureFilter, domainFilter, pageSize, page],
  );

  useEffect(() => {
    router.replace(`/admin/knowledge/skills${currentFilterQuery}`, { scroll: false });
  }, [currentFilterQuery, router]);

  const loadSkillsPage = useCallback(async () => {
    const reqId = ++fetchSeqRef.current;
    setIsLoading(true);
    setErrorInfo(null);
    try {
      // Request pageSize + 1 rows from server-side pagination to detect next page without scanning the full taxonomy.
      const rows = await fetchSsksSkills({
        limit: pageSize + 1,
        offset: (page - 1) * pageSize,
        status: statusFilter || undefined,
        skill_type: typeFilter || undefined,
        skill_nature: natureFilter || undefined,
        domain_id: domainFilter || undefined,
        search: debouncedSearch || undefined,
      });
      if (fetchSeqRef.current !== reqId) return;

      const hasMore = rows.length > pageSize;
      const visible = hasMore ? rows.slice(0, pageSize) : rows;
      setSkills(visible);
      setHasNextPage(hasMore);
      setIsLoading(false);

      // Enrich only the visible page rows with domains and alias counts using bounded concurrency.
      const enrichedResults = await mapWithConcurrency(visible, 6, async (sk) => {
        const [domsRes, aliasesRes] = await Promise.allSettled([
          fetchSsksSkillDomains(sk.skill_id),
          fetchSsksSkillAliases(sk.skill_id),
        ]);
        return {
          skillId: sk.skill_id,
          domains: domsRes.status === "fulfilled" ? domsRes.value : [],
          aliasCount: aliasesRes.status === "fulfilled" ? aliasesRes.value.length : null,
        };
      });
      if (fetchSeqRef.current !== reqId) return;

      const nextMap: Record<string, RowEnrichment> = {};
      for (const res of enrichedResults) {
        if (res.status === "fulfilled") {
          nextMap[res.value.skillId] = {
            domains: res.value.domains,
            aliasCount: res.value.aliasCount,
          };
        }
      }
      setEnrichmentMap(nextMap);
    } catch (err) {
      if (fetchSeqRef.current !== reqId) return;
      const formatted = formatKnowledgeError(err, "Failed to load canonical skills.");
      setSkills([]);
      setHasNextPage(false);
      setErrorInfo({ title: formatted.title, message: formatted.message });
      setIsLoading(false);
    }
  }, [pageSize, page, statusFilter, typeFilter, natureFilter, domainFilter, debouncedSearch]);

  useEffect(() => {
    // Defer async fetch start outside synchronous effect body to avoid cascading renders.
    const timer = setTimeout(() => {
      void loadSkillsPage();
    }, 0);
    return () => clearTimeout(timer);
  }, [loadSkillsPage]);

  const sortedSkills = useMemo(() => {
    const copy = [...skills];
    copy.sort((a, b) => {
      const av =
        sortField === "updated_at"
          ? new Date(a.updated_at).getTime()
          : sortField === "preferred_name"
            ? a.preferred_name.toLowerCase()
            : a.skill_id;
      const bv =
        sortField === "updated_at"
          ? new Date(b.updated_at).getTime()
          : sortField === "preferred_name"
            ? b.preferred_name.toLowerCase()
            : b.skill_id;
      if (av < bv) return sortAsc ? -1 : 1;
      if (av > bv) return sortAsc ? 1 : -1;
      return 0;
    });
    return copy;
  }, [skills, sortField, sortAsc]);

  const toggleSort = (field: SortField) => {
    if (sortField === field) {
      setSortAsc((prev) => !prev);
    } else {
      setSortField(field);
      setSortAsc(field !== "updated_at");
    }
  };

  const openRetireDialog = async (skill: SkillItem) => {
    setRetireTarget(skill);
    setRetireError(null);
    setRetireWarning("Checking active references (relationships, aliases, domains)...");
    try {
      const [outRels, inRels, aliases, doms] = await Promise.all([
        fetchSsksRelationships({ source_skill_id: skill.skill_id, limit: 500 }),
        fetchSsksRelationships({ target_skill_id: skill.skill_id, limit: 500 }),
        fetchSsksSkillAliases(skill.skill_id),
        fetchSsksSkillDomains(skill.skill_id),
      ]);
      const relCount = outRels.length + inRels.length;
      if (relCount > 0 || aliases.length > 0 || doms.length > 0) {
        setRetireWarning(
          `Referenced by ${relCount} skill relationship(s), ${aliases.length} alias(es), and ${doms.length} domain(s). SSKS uses soft retirement (status = RETIRED) to preserve referential integrity instead of hard deletion.`,
        );
      } else {
        setRetireWarning(
          "No active relationships, aliases, or domains were found. Retiring sets status to RETIRED cleanly (SSKS does not support hard deletion of canonical skills).",
        );
      }
    } catch {
      setRetireWarning(
        "Unable to pre-check all references; retiring sets status = RETIRED and preserves existing records.",
      );
    }
  };

  const handleConfirmRetire = async () => {
    if (!retireTarget) return;
    setIsRetiring(true);
    setRetireError(null);
    try {
      const retired = await retireSsksSkill(retireTarget.skill_id);
      setRetireTarget(null);
      setFeedback(`Retired canonical skill "${retired.preferred_name}" (${retired.skill_id}).`);
      await loadSkillsPage();
    } catch (err) {
      setRetireError(formatKnowledgeError(err, "Failed to retire skill.").message);
    } finally {
      setIsRetiring(false);
    }
  };

  const handleResetFilters = () => {
    setSearchInput("");
    setDebouncedSearch("");
    setStatusFilter("");
    setTypeFilter("");
    setNatureFilter("");
    setDomainFilter("");
    setPage(1);
  };

  const profileReturnParam = currentFilterQuery ? `?from=${encodeURIComponent(currentFilterQuery)}` : "";

  return (
    <div className="space-y-5">
      <KnowledgeWorkspaceNav
        breadcrumbs={[
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Skills" },
        ]}
      />

      {/* Page Header */}
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d]">
        <div className="flex items-start gap-3">
          <div className="flex size-11 shrink-0 items-center justify-center rounded-xl border-2 border-ink bg-[#7DF9FF]">
            <BookOpen className="size-5.5 text-ink" />
          </div>
          <div>
            <h1 className="text-xl font-black text-ink">Canonical Skills</h1>
            <p className="text-xs text-muted">
              Server-paginated catalog with domain links, alias counts, profile navigation, and safe retirement lifecycle.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => {
            setEditingSkill(null);
            setModalMode("create");
          }}
          className="inline-flex items-center gap-1.5 rounded-xl border-2 border-ink bg-[#D0FFA4] px-4 py-2 text-xs font-black text-ink shadow-[3px_3px_0px_#0d0d0d] hover:bg-[#beff80] cursor-pointer"
        >
          <Plus className="size-4" />
          Create Skill
        </button>
      </div>

      {feedback && (
        <div className="flex items-center justify-between rounded-xl border-2 border-ink bg-[#d0ffa4] px-4 py-2.5 text-xs font-black text-ink">
          <span>{feedback}</span>
          <button type="button" onClick={() => setFeedback(null)} className="underline cursor-pointer">
            Dismiss
          </button>
        </div>
      )}

      {/* Search & Filters Bar */}
      <div className="rounded-2xl border-2 border-ink bg-white p-4 shadow-[4px_4px_0px_#0d0d0d] space-y-3">
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-6">
          <div className="relative lg:col-span-2">
            <Search className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by preferred name or Skill ID..."
              className="w-full rounded-lg border-2 border-ink bg-[#FAF8F5] py-2 pl-9 pr-3 text-xs font-medium text-ink focus:bg-white focus:outline-none"
            />
          </div>

          <select
            value={statusFilter}
            onChange={(e) => {
              setStatusFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border-2 border-ink bg-[#FAF8F5] px-2.5 py-2 text-xs font-bold text-ink"
          >
            <option value="">All Statuses</option>
            {ENTITY_STATUS_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>

          <select
            value={typeFilter}
            onChange={(e) => {
              setTypeFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border-2 border-ink bg-[#FAF8F5] px-2.5 py-2 text-xs font-bold text-ink"
          >
            <option value="">All Skill Types</option>
            {SKILL_TYPE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>

          <select
            value={natureFilter}
            onChange={(e) => {
              setNatureFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border-2 border-ink bg-[#FAF8F5] px-2.5 py-2 text-xs font-bold text-ink"
          >
            <option value="">All Natures</option>
            {SKILL_NATURE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>
                {o.label}
              </option>
            ))}
          </select>

          <select
            value={domainFilter}
            onChange={(e) => {
              setDomainFilter(e.target.value);
              setPage(1);
            }}
            className="rounded-lg border-2 border-ink bg-[#FAF8F5] px-2.5 py-2 text-xs font-bold text-ink"
          >
            <option value="">All Domains</option>
            {domains.map((d) => (
              <option key={d.domain_id} value={d.domain_id}>
                {d.name} ({d.code})
              </option>
            ))}
          </select>
        </div>

        <div className="flex flex-wrap items-center justify-between gap-2 pt-1 text-xs">
          <div className="flex items-center gap-2 text-muted">
            <Filter className="size-3.5" />
            <span>
              Page size:
            </span>
            <select
              value={pageSize}
              onChange={(e) => {
                setPageSize(Number(e.target.value) as KnowledgePageSize);
                setPage(1);
              }}
              className="rounded border border-ink bg-[#FAF8F5] px-2 py-1 text-xs font-black text-ink"
            >
              {PAGE_SIZE_OPTIONS.map((n) => (
                <option key={n} value={n}>
                  {n} rows
                </option>
              ))}
            </select>
          </div>

          <div className="flex items-center gap-2">
            {(searchInput || statusFilter || typeFilter || natureFilter || domainFilter) && (
              <button
                type="button"
                onClick={handleResetFilters}
                className="rounded-lg border border-ink bg-[#FAF8F5] px-2.5 py-1 text-xs font-bold text-ink hover:bg-white cursor-pointer"
              >
                Clear Filters
              </button>
            )}
            <button
              type="button"
              onClick={() => void loadSkillsPage()}
              className="inline-flex items-center gap-1 rounded-lg border border-ink bg-white px-2.5 py-1 text-xs font-bold text-ink hover:bg-[#FAF8F5] cursor-pointer"
            >
              <RotateCcw className="size-3" />
              Refresh
            </button>
          </div>
        </div>
      </div>

      {/* Table Card */}
      <div className="overflow-hidden rounded-2xl border-2 border-ink bg-white shadow-[4px_4px_0px_#0d0d0d]">
        {isLoading ? (
          <div className="flex items-center justify-center gap-2 p-10 text-xs font-bold text-muted">
            <Loader2 className="size-4 animate-spin text-ink" />
            <span>Loading canonical skills...</span>
          </div>
        ) : errorInfo ? (
          <div className="p-8 text-center space-y-2 bg-[#ffbaba]/30">
            <div className="inline-flex items-center gap-1.5 text-sm font-black text-ink">
              <AlertCircle className="size-4 text-red-700" />
              <span>{errorInfo.title}</span>
            </div>
            <p className="text-xs font-medium text-ink/90">{errorInfo.message}</p>
            <button
              type="button"
              onClick={() => void loadSkillsPage()}
              className="mt-2 inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-3.5 py-1.5 text-xs font-black text-ink cursor-pointer"
            >
              <RotateCcw className="size-3.5" />
              Retry
            </button>
          </div>
        ) : sortedSkills.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-sm font-black text-ink">No canonical skills matched the active criteria.</p>
            <p className="text-xs text-muted">
              Try adjusting your search query or clearing status/domain filters.
            </p>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full border-collapse text-left text-xs">
              <thead>
                <tr className="border-b-2 border-ink bg-[#FAF8F5] text-[10px] font-black uppercase tracking-wider text-muted">
                  <th className="px-3.5 py-3">
                    <button
                      type="button"
                      onClick={() => toggleSort("skill_id")}
                      className="inline-flex items-center gap-1 hover:text-ink cursor-pointer"
                    >
                      Skill ID <ArrowUpDown className="size-3" />
                    </button>
                  </th>
                  <th className="px-3.5 py-3">
                    <button
                      type="button"
                      onClick={() => toggleSort("preferred_name")}
                      className="inline-flex items-center gap-1 hover:text-ink cursor-pointer"
                    >
                      Preferred Name <ArrowUpDown className="size-3" />
                    </button>
                  </th>
                  <th className="px-3 py-3">Skill Type</th>
                  <th className="px-3 py-3">Nature</th>
                  <th className="px-3 py-3">Associated Domains</th>
                  <th className="px-3 py-3">Aliases</th>
                  <th className="px-3 py-3">Status</th>
                  <th className="px-3.5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink/10">
                {sortedSkills.map((sk) => {
                  const enr = enrichmentMap[sk.skill_id];
                  const profileHref = `/admin/knowledge/skills/${encodeURIComponent(sk.skill_id)}${profileReturnParam}`;
                  return (
                    <tr key={sk.skill_id} className="hover:bg-[#FAF8F5]">
                      <td className="px-3.5 py-3 font-mono font-bold text-ink whitespace-nowrap">
                        <Link href={profileHref} className="hover:underline">
                          {sk.skill_id}
                        </Link>
                      </td>
                      <td className="px-3.5 py-3 font-black text-ink max-w-[220px]">
                        <Link href={profileHref} className="block truncate hover:underline">
                          {sk.preferred_name}
                        </Link>
                      </td>
                      <td className="px-3 py-3 text-muted whitespace-nowrap">
                        {formatEnumLabel(sk.skill_type)}
                      </td>
                      <td className="px-3 py-3 text-muted whitespace-nowrap">
                        {formatEnumLabel(sk.skill_nature)}
                      </td>
                      <td className="px-3 py-3">
                        {!enr ? (
                          <span className="text-[11px] text-muted">Loading...</span>
                        ) : enr.domains.length === 0 ? (
                          <span className="text-[11px] text-muted">None</span>
                        ) : (
                          <div className="flex flex-wrap gap-1">
                            {enr.domains.map((d) => (
                              <span
                                key={d.domain_id}
                                className="rounded border border-ink/40 bg-[#FAF8F5] px-1.5 py-0.5 text-[10px] font-bold text-ink"
                              >
                                {d.code}
                              </span>
                            ))}
                          </div>
                        )}
                      </td>
                      <td className="px-3 py-3 font-mono font-bold text-ink">
                        {!enr ? "..." : enr.aliasCount ?? "—"}
                      </td>
                      <td className="px-3 py-3">
                        <span
                          className={`inline-block rounded border px-2 py-0.5 text-[10px] font-black ${getStatusBadgeClass(sk.status)}`}
                        >
                          {sk.status}
                        </span>
                      </td>
                      <td className="px-3.5 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <Link
                            href={profileHref}
                            className="inline-flex items-center gap-1 rounded border border-ink bg-white px-2 py-1 text-[11px] font-bold text-ink hover:bg-[#7DF9FF]/40"
                          >
                            <Eye className="size-3" />
                            Profile
                          </Link>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingSkill(sk);
                              setModalMode("edit");
                            }}
                            className="rounded border border-ink bg-white p-1 text-ink hover:bg-[#FFE66D]/50 cursor-pointer"
                            title="Edit skill"
                          >
                            <Edit3 className="size-3" />
                          </button>
                          {sk.status !== "RETIRED" && (
                            <button
                              type="button"
                              onClick={() => void openRetireDialog(sk)}
                              className="rounded border border-ink bg-white p-1 text-ink hover:bg-[#ffbaba] cursor-pointer"
                              title="Retire skill"
                            >
                              <PowerOff className="size-3" />
                            </button>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Server Pagination Controls */}
        <div className="flex flex-wrap items-center justify-between gap-2 border-t-2 border-ink bg-[#FAF8F5] px-4 py-3 text-xs">
          <span className="font-semibold text-muted">
            Page {page} · Showing{" "}
            {sortedSkills.length === 0
              ? "0"
              : `${(page - 1) * pageSize + 1}–${(page - 1) * pageSize + sortedSkills.length}`}{" "}
            (total count not returned by SSKS endpoint)
          </span>
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={page <= 1 || isLoading}
              onClick={() => setPage((p) => Math.max(1, p - 1))}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-2.5 py-1 font-bold text-ink disabled:opacity-40 cursor-pointer"
            >
              <ChevronLeft className="size-3.5" />
              Prev
            </button>
            <button
              type="button"
              disabled={!hasNextPage || isLoading}
              onClick={() => setPage((p) => p + 1)}
              className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-2.5 py-1 font-bold text-ink disabled:opacity-40 cursor-pointer"
            >
              Next
              <ChevronRight className="size-3.5" />
            </button>
          </div>
        </div>
      </div>

      {modalMode && (
        <SkillFormModal
          mode={modalMode}
          initialSkill={editingSkill}
          domains={domains}
          onClose={() => setModalMode(null)}
          onSuccess={(saved) => {
            setModalMode(null);
            setFeedback(
              modalMode === "create"
                ? `Created canonical skill "${saved.preferred_name}" (${saved.skill_id}).`
                : `Updated canonical skill "${saved.preferred_name}" (${saved.skill_id}).`,
            );
            void loadSkillsPage();
          }}
        />
      )}

      <KnowledgeConfirmDialog
        isOpen={retireTarget !== null}
        title="Retire Canonical Skill"
        entitySummary={retireTarget ? `${retireTarget.skill_id} — ${retireTarget.preferred_name}` : ""}
        description="Retiring sets status to RETIRED cleanly and records retired_at without breaking downstream skill references."
        warningNote={retireWarning}
        confirmLabel="Confirm Retire"
        tone="warning"
        isProcessing={isRetiring}
        error={retireError}
        onCancel={() => setRetireTarget(null)}
        onConfirm={() => void handleConfirmRetire()}
      />
    </div>
  );
}
