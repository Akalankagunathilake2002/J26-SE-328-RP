"use client";

import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import {
  AlertCircle,
  ArrowUpDown,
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
  UserCheck,
} from "lucide-react";

import {
  fetchSsksDomains,
  fetchSsksRoleAliases,
  fetchSsksRoleDomains,
  fetchSsksRoles,
  retireSsksRole,
  type DomainItem,
  type RoleItem,
} from "@/lib/ssksApi";
import {
  ENTITY_STATUS_OPTIONS,
  PAGE_SIZE_OPTIONS,
  buildQuerySuffix,
  formatKnowledgeError,
  getStatusBadgeClass,
  mapWithConcurrency,
  type KnowledgePageSize,
} from "./knowledgeHelpers";
import { KnowledgeWorkspaceNav } from "./KnowledgeWorkspaceNav";
import { RoleFormModal } from "./KnowledgeModals";
import { KnowledgeConfirmDialog } from "./KnowledgeConfirmDialog";

interface RoleRowEnrichment {
  domains: DomainItem[];
  aliasCount: number | null;
}

type SortField = "role_id" | "preferred_name" | "updated_at";

export interface RolesManagerViewProps {
  initialDomains?: DomainItem[];
}

export function RolesManagerView({ initialDomains = [] }: RolesManagerViewProps) {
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
  const [domainFilter, setDomainFilter] = useState(urlParams.get("domain_id") ?? "");
  const [pageSize, setPageSize] = useState<KnowledgePageSize>(initialPageSize);
  const [page, setPage] = useState(initialPage);
  const [sortField, setSortField] = useState<SortField>("role_id");
  const [sortAsc, setSortAsc] = useState(true);

  const [roles, setRoles] = useState<RoleItem[]>([]);
  const [hasNextPage, setHasNextPage] = useState(false);
  const [enrichmentMap, setEnrichmentMap] = useState<Record<string, RoleRowEnrichment>>({});
  const [isLoading, setIsLoading] = useState(true);
  const [errorInfo, setErrorInfo] = useState<{ title: string; message: string } | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const [modalMode, setModalMode] = useState<"create" | "edit" | null>(null);
  const [editingRole, setEditingRole] = useState<RoleItem | null>(null);

  const [retireTarget, setRetireTarget] = useState<RoleItem | null>(null);
  const [retireWarning, setRetireWarning] = useState<string | null>(null);
  const [isRetiring, setIsRetiring] = useState(false);
  const [retireError, setRetireError] = useState<string | null>(null);

  const fetchSeqRef = useRef(0);

  useEffect(() => {
    if (initialDomains.length === 0) {
      fetchSsksDomains().then(setDomains).catch(() => {});
    }
  }, [initialDomains.length]);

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

  const currentFilterQuery = useMemo(
    () =>
      buildQuerySuffix({
        search: debouncedSearch || undefined,
        status: statusFilter || undefined,
        domain_id: domainFilter || undefined,
        limit: pageSize !== 10 ? pageSize : undefined,
        page: page > 1 ? page : undefined,
      }),
    [debouncedSearch, statusFilter, domainFilter, pageSize, page],
  );

  useEffect(() => {
    router.replace(`/admin/knowledge/roles${currentFilterQuery}`, { scroll: false });
  }, [currentFilterQuery, router]);

  const loadRolesPage = useCallback(async () => {
    const reqId = ++fetchSeqRef.current;
    setIsLoading(true);
    setErrorInfo(null);
    try {
      const rows = await fetchSsksRoles({
        limit: pageSize + 1,
        offset: (page - 1) * pageSize,
        status: statusFilter || undefined,
        domain_id: domainFilter || undefined,
        search: debouncedSearch || undefined,
      });
      if (fetchSeqRef.current !== reqId) return;

      const hasMore = rows.length > pageSize;
      const visible = hasMore ? rows.slice(0, pageSize) : rows;
      setRoles(visible);
      setHasNextPage(hasMore);
      setIsLoading(false);

      const enriched = await mapWithConcurrency(visible, 6, async (rl) => {
        const [domsRes, aliasesRes] = await Promise.allSettled([
          fetchSsksRoleDomains(rl.role_id),
          fetchSsksRoleAliases(rl.role_id),
        ]);
        return {
          roleId: rl.role_id,
          domains: domsRes.status === "fulfilled" ? domsRes.value : [],
          aliasCount: aliasesRes.status === "fulfilled" ? aliasesRes.value.length : null,
        };
      });
      if (fetchSeqRef.current !== reqId) return;

      const nextMap: Record<string, RoleRowEnrichment> = {};
      for (const res of enriched) {
        if (res.status === "fulfilled") {
          nextMap[res.value.roleId] = {
            domains: res.value.domains,
            aliasCount: res.value.aliasCount,
          };
        }
      }
      setEnrichmentMap(nextMap);
    } catch (err) {
      if (fetchSeqRef.current !== reqId) return;
      const formatted = formatKnowledgeError(err, "Failed to load canonical roles.");
      setRoles([]);
      setHasNextPage(false);
      setErrorInfo({ title: formatted.title, message: formatted.message });
      setIsLoading(false);
    }
  }, [pageSize, page, statusFilter, domainFilter, debouncedSearch]);

  useEffect(() => {
    // Defer async fetch start outside synchronous effect body to avoid cascading renders.
    const timer = setTimeout(() => {
      void loadRolesPage();
    }, 0);
    return () => clearTimeout(timer);
  }, [loadRolesPage]);

  const sortedRoles = useMemo(() => {
    const copy = [...roles];
    copy.sort((a, b) => {
      const av =
        sortField === "updated_at"
          ? new Date(a.updated_at).getTime()
          : sortField === "preferred_name"
            ? a.preferred_name.toLowerCase()
            : a.role_id;
      const bv =
        sortField === "updated_at"
          ? new Date(b.updated_at).getTime()
          : sortField === "preferred_name"
            ? b.preferred_name.toLowerCase()
            : b.role_id;
      if (av < bv) return sortAsc ? -1 : 1;
      if (av > bv) return sortAsc ? 1 : -1;
      return 0;
    });
    return copy;
  }, [roles, sortField, sortAsc]);

  const toggleSort = (field: SortField) => {
    if (sortField === field) {
      setSortAsc((prev) => !prev);
    } else {
      setSortField(field);
      setSortAsc(field !== "updated_at");
    }
  };

  const openRetireDialog = async (role: RoleItem) => {
    setRetireTarget(role);
    setRetireError(null);
    setRetireWarning("Checking active references (aliases and domain links)...");
    try {
      const [aliases, doms] = await Promise.all([
        fetchSsksRoleAliases(role.role_id),
        fetchSsksRoleDomains(role.role_id),
      ]);
      if (aliases.length > 0 || doms.length > 0) {
        setRetireWarning(
          `Associated with ${aliases.length} alias(es) and ${doms.length} domain(s). SSKS uses soft retirement (status = RETIRED) cleanly without deleting referenced canonical roles.`,
        );
      } else {
        setRetireWarning(
          "No active aliases or domains were found. Retiring sets status = RETIRED cleanly (SSKS does not support hard deletion of canonical roles).",
        );
      }
    } catch {
      setRetireWarning("Unable to pre-check references; retiring sets status = RETIRED.");
    }
  };

  const handleConfirmRetire = async () => {
    if (!retireTarget) return;
    setIsRetiring(true);
    setRetireError(null);
    try {
      const retired = await retireSsksRole(retireTarget.role_id);
      setRetireTarget(null);
      setFeedback(`Retired canonical role "${retired.preferred_name}" (${retired.role_id}).`);
      await loadRolesPage();
    } catch (err) {
      setRetireError(formatKnowledgeError(err, "Failed to retire role.").message);
    } finally {
      setIsRetiring(false);
    }
  };

  const handleResetFilters = () => {
    setSearchInput("");
    setDebouncedSearch("");
    setStatusFilter("");
    setDomainFilter("");
    setPage(1);
  };

  const profileReturnParam = currentFilterQuery ? `?from=${encodeURIComponent(currentFilterQuery)}` : "";

  return (
    <div className="space-y-5">
      <KnowledgeWorkspaceNav
        breadcrumbs={[
          { label: "Shared Knowledge", href: "/admin/knowledge" },
          { label: "Roles" },
        ]}
      />

      <div className="flex flex-wrap items-center justify-between gap-3 rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d]">
        <div className="flex items-start gap-3">
          <div className="flex size-11 shrink-0 items-center justify-center rounded-xl border-2 border-ink bg-[#FFE66D]">
            <UserCheck className="size-5.5 text-ink" />
          </div>
          <div>
            <h1 className="text-xl font-black text-ink">Canonical Roles</h1>
            <p className="text-xs text-muted">
              Manage job/career role concepts, domain links, role aliases, and retirement states.
            </p>
          </div>
        </div>
        <button
          type="button"
          onClick={() => {
            setEditingRole(null);
            setModalMode("create");
          }}
          className="inline-flex items-center gap-1.5 rounded-xl border-2 border-ink bg-[#D0FFA4] px-4 py-2 text-xs font-black text-ink shadow-[3px_3px_0px_#0d0d0d] hover:bg-[#beff80] cursor-pointer"
        >
          <Plus className="size-4" />
          Create Role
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

      {/* Search & Filters */}
      <div className="rounded-2xl border-2 border-ink bg-white p-4 shadow-[4px_4px_0px_#0d0d0d] space-y-3">
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
          <div className="relative lg:col-span-2">
            <Search className="absolute left-3 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
            <input
              type="text"
              value={searchInput}
              onChange={(e) => setSearchInput(e.target.value)}
              placeholder="Search by role preferred name or Role ID..."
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
            <span>Page size:</span>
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
            {(searchInput || statusFilter || domainFilter) && (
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
              onClick={() => void loadRolesPage()}
              className="inline-flex items-center gap-1 rounded-lg border border-ink bg-white px-2.5 py-1 text-xs font-bold text-ink hover:bg-[#FAF8F5] cursor-pointer"
            >
              <RotateCcw className="size-3" />
              Refresh
            </button>
          </div>
        </div>
      </div>

      {/* Table */}
      <div className="overflow-hidden rounded-2xl border-2 border-ink bg-white shadow-[4px_4px_0px_#0d0d0d]">
        {isLoading ? (
          <div className="flex items-center justify-center gap-2 p-10 text-xs font-bold text-muted">
            <Loader2 className="size-4 animate-spin text-ink" />
            <span>Loading canonical roles...</span>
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
              onClick={() => void loadRolesPage()}
              className="mt-2 inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-3.5 py-1.5 text-xs font-black text-ink cursor-pointer"
            >
              <RotateCcw className="size-3.5" />
              Retry
            </button>
          </div>
        ) : sortedRoles.length === 0 ? (
          <div className="p-10 text-center space-y-2">
            <p className="text-sm font-black text-ink">No canonical roles matched the active criteria.</p>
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
                      onClick={() => toggleSort("role_id")}
                      className="inline-flex items-center gap-1 hover:text-ink cursor-pointer"
                    >
                      Role ID <ArrowUpDown className="size-3" />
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
                  <th className="px-3 py-3">Description</th>
                  <th className="px-3 py-3">Domains</th>
                  <th className="px-3 py-3">Aliases</th>
                  <th className="px-3 py-3">Status</th>
                  <th className="px-3.5 py-3 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-ink/10">
                {sortedRoles.map((rl) => {
                  const enr = enrichmentMap[rl.role_id];
                  const profileHref = `/admin/knowledge/roles/${encodeURIComponent(rl.role_id)}${profileReturnParam}`;
                  return (
                    <tr key={rl.role_id} className="hover:bg-[#FAF8F5]">
                      <td className="px-3.5 py-3 font-mono font-bold text-ink whitespace-nowrap">
                        <Link href={profileHref} className="hover:underline">
                          {rl.role_id}
                        </Link>
                      </td>
                      <td className="px-3.5 py-3 font-black text-ink max-w-[200px]">
                        <Link href={profileHref} className="block truncate hover:underline">
                          {rl.preferred_name}
                        </Link>
                      </td>
                      <td className="px-3 py-3 text-muted max-w-[260px]">
                        <span className="line-clamp-2">{rl.description || "—"}</span>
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
                          className={`inline-block rounded border px-2 py-0.5 text-[10px] font-black ${getStatusBadgeClass(rl.status)}`}
                        >
                          {rl.status}
                        </span>
                      </td>
                      <td className="px-3.5 py-3 text-right whitespace-nowrap">
                        <div className="inline-flex items-center gap-1.5">
                          <Link
                            href={profileHref}
                            className="inline-flex items-center gap-1 rounded border border-ink bg-white px-2 py-1 text-[11px] font-bold text-ink hover:bg-[#FFE66D]/50"
                          >
                            <Eye className="size-3" />
                            Profile
                          </Link>
                          <button
                            type="button"
                            onClick={() => {
                              setEditingRole(rl);
                              setModalMode("edit");
                            }}
                            className="rounded border border-ink bg-white p-1 text-ink hover:bg-[#FFE66D]/50 cursor-pointer"
                            title="Edit role"
                          >
                            <Edit3 className="size-3" />
                          </button>
                          {rl.status !== "RETIRED" && (
                            <button
                              type="button"
                              onClick={() => void openRetireDialog(rl)}
                              className="rounded border border-ink bg-white p-1 text-ink hover:bg-[#ffbaba] cursor-pointer"
                              title="Retire role"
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

        <div className="flex flex-wrap items-center justify-between gap-2 border-t-2 border-ink bg-[#FAF8F5] px-4 py-3 text-xs">
          <span className="font-semibold text-muted">
            Page {page} · Showing{" "}
            {sortedRoles.length === 0
              ? "0"
              : `${(page - 1) * pageSize + 1}–${(page - 1) * pageSize + sortedRoles.length}`}{" "}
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
        <RoleFormModal
          mode={modalMode}
          initialRole={editingRole}
          domains={domains}
          onClose={() => setModalMode(null)}
          onSuccess={(saved) => {
            setModalMode(null);
            setFeedback(
              modalMode === "create"
                ? `Created canonical role "${saved.preferred_name}" (${saved.role_id}).`
                : `Updated canonical role "${saved.preferred_name}" (${saved.role_id}).`,
            );
            void loadRolesPage();
          }}
        />
      )}

      <KnowledgeConfirmDialog
        isOpen={retireTarget !== null}
        title="Retire Canonical Role"
        entitySummary={retireTarget ? `${retireTarget.role_id} — ${retireTarget.preferred_name}` : ""}
        description="Retiring sets status to RETIRED cleanly and records retired_at without breaking existing role references."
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
