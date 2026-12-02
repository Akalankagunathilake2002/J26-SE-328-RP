"use client";

import { useCallback, useState } from "react";
import Link from "next/link";
import {
  AlertCircle,
  ArrowRight,
  BookOpen,
  Clock,
  GitBranch,
  Globe,
  Loader2,
  Plus,
  RotateCcw,
  UserCheck,
} from "lucide-react";

import {
  fetchSsksDomains,
  fetchSsksRelationshipsAll,
  fetchSsksRolesAll,
  fetchSsksSkillsAll,
  fetchSsksSources,
  type DomainItem,
  type KnowledgeSourceItem,
  type RoleItem,
  type SkillItem,
  type SkillRelationshipItem,
} from "@/lib/ssksApi";
import {
  formatDateTimeShort,
  formatKnowledgeError,
  getRelationshipTypeBadgeClass,
  getStatusBadgeClass,
} from "./knowledgeHelpers";
import { KnowledgeWorkspaceNav } from "./KnowledgeWorkspaceNav";
import {
  DomainFormModal,
  RelationshipFormModal,
  RoleFormModal,
  SkillFormModal,
} from "./KnowledgeModals";

export interface KnowledgeOverviewProps {
  initialSkills?: SkillItem[];
  initialRoles?: RoleItem[];
  initialDomains?: DomainItem[];
  initialRelationships?: SkillRelationshipItem[];
  initialSources?: KnowledgeSourceItem[];
  initialError?: string | null;
}

type QuickModalType = "SKILL" | "ROLE" | "RELATIONSHIP" | "DOMAIN" | null;

export function KnowledgeOverviewView({
  initialSkills,
  initialRoles,
  initialDomains,
  initialRelationships,
  initialSources,
  initialError = null,
}: KnowledgeOverviewProps) {
  const [skills, setSkills] = useState<SkillItem[]>(initialSkills ?? []);
  const [roles, setRoles] = useState<RoleItem[]>(initialRoles ?? []);
  const [domains, setDomains] = useState<DomainItem[]>(initialDomains ?? []);
  const [relationships, setRelationships] = useState<SkillRelationshipItem[]>(
    initialRelationships ?? [],
  );
  const [sources, setSources] = useState<KnowledgeSourceItem[]>(initialSources ?? []);
  const [isRefreshing, setIsRefreshing] = useState(false);
  const [errorInfo, setErrorInfo] = useState<{
    title: string;
    message: string;
  } | null>(() =>
    initialError ? { title: "Failed to Load Shared Knowledge Overview", message: initialError } : null,
  );
  const [quickModal, setQuickModal] = useState<QuickModalType>(null);
  const [feedback, setFeedback] = useState<string | null>(null);

  const reloadOverview = useCallback(async () => {
    setIsRefreshing(true);
    setErrorInfo(null);
    try {
      const [s, r, d, rel, src] = await Promise.all([
        fetchSsksSkillsAll(),
        fetchSsksRolesAll(),
        fetchSsksDomains(),
        fetchSsksRelationshipsAll(),
        fetchSsksSources({ limit: 100 }),
      ]);
      setSkills(s);
      setRoles(r);
      setDomains(d);
      setRelationships(rel);
      setSources(src);
    } catch (err) {
      const formatted = formatKnowledgeError(err, "Failed to refresh overview statistics.");
      setErrorInfo({ title: formatted.title, message: formatted.message });
    } finally {
      setIsRefreshing(false);
    }
  }, []);

  const activeSkillsCount = skills.filter((s) => s.status === "ACTIVE").length;
  const activeRolesCount = roles.filter((r) => r.status === "ACTIVE").length;
  const activeDomainsCount = domains.filter((d) => d.status === "ACTIVE").length;
  const verifiedRelationshipsCount = relationships.filter(
    (rel) => rel.verification_status === "VERIFIED",
  ).length;

  const skillNameMap = new Map(skills.map((s) => [s.skill_id, s.preferred_name]));

  // Combine skills, roles, and relationships ordered by updated_at DESC (domains lack timestamps in schema).
  const recentRecords = [
    ...skills.map((s) => ({
      kind: "Skill" as const,
      id: s.skill_id,
      title: s.preferred_name,
      status: s.status,
      updatedAt: s.updated_at,
      href: `/admin/knowledge/skills/${encodeURIComponent(s.skill_id)}`,
      badgeClass: "bg-[#7DF9FF]",
    })),
    ...roles.map((r) => ({
      kind: "Role" as const,
      id: r.role_id,
      title: r.preferred_name,
      status: r.status,
      updatedAt: r.updated_at,
      href: `/admin/knowledge/roles/${encodeURIComponent(r.role_id)}`,
      badgeClass: "bg-[#FFE66D]",
    })),
    ...relationships.map((rel) => ({
      kind: "Relationship" as const,
      id: rel.relationship_id.slice(0, 8),
      title: `${skillNameMap.get(rel.source_skill_id) || rel.source_skill_id} -> ${
        skillNameMap.get(rel.target_skill_id) || rel.target_skill_id
      }`,
      status: rel.verification_status,
      updatedAt: rel.updated_at,
      href: `/admin/knowledge/relationships/${encodeURIComponent(rel.relationship_id)}`,
      badgeClass: getRelationshipTypeBadgeClass(rel.relationship_type),
    })),
  ]
    .sort((a, b) => new Date(b.updatedAt).getTime() - new Date(a.updatedAt).getTime())
    .slice(0, 8);

  return (
    <div className="space-y-5">
      <KnowledgeWorkspaceNav breadcrumbs={[{ label: "Shared Knowledge Overview" }]} />

      {/* Header + Quick Create */}
      <div className="flex flex-wrap items-start justify-between gap-4 rounded-2xl border-2 border-ink bg-[#D6F5EC] p-5 shadow-[4px_4px_0px_#0d0d0d]">
        <div className="space-y-1">
          <h1 className="text-2xl font-black tracking-tight text-ink">
            Shared Knowledge Management
          </h1>
          <p className="max-w-2xl text-xs sm:text-sm font-medium text-ink/80">
            Administer Skillaro&apos;s canonical SSKS taxonomy across dedicated workspaces for Skills, Roles, Skill Relationships, and Industry Domains.
          </p>
        </div>
        <button
          type="button"
          disabled={isRefreshing}
          onClick={() => void reloadOverview()}
          className="inline-flex items-center gap-1.5 rounded-xl border-2 border-ink bg-white px-3.5 py-2 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] hover:bg-[#fff9f2] disabled:opacity-50 cursor-pointer"
        >
          {isRefreshing ? <Loader2 className="size-3.5 animate-spin" /> : <RotateCcw className="size-3.5" />}
          Refresh Live Data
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

      {errorInfo && (
        <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border-2 border-ink bg-[#ffbaba] p-4 text-xs text-ink">
          <div className="flex items-start gap-2">
            <AlertCircle className="mt-0.5 size-4 shrink-0" />
            <div>
              <p className="font-black">{errorInfo.title}</p>
              <p className="font-medium">{errorInfo.message}</p>
            </div>
          </div>
          <button
            type="button"
            disabled={isRefreshing}
            onClick={() => void reloadOverview()}
            className="inline-flex items-center gap-1 rounded-lg border-2 border-ink bg-white px-3 py-1.5 font-black text-ink cursor-pointer"
          >
            <RotateCcw className="size-3.5" />
            Retry
          </button>
        </div>
      )}

      {/* Live Statistics & Quick Section Navigation */}
      {!errorInfo && (
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2 lg:grid-cols-4">
          <Link
            href="/admin/knowledge/skills"
            className="group rounded-2xl border-2 border-ink bg-white p-4 shadow-[4px_4px_0px_#0d0d0d] transition-transform hover:-translate-y-0.5"
          >
            <div className="flex items-center justify-between">
              <div className="flex size-10 items-center justify-center rounded-xl border-2 border-ink bg-[#7DF9FF]">
                <BookOpen className="size-5 text-ink" />
              </div>
              <ArrowRight className="size-4 text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-ink" />
            </div>
            <p className="mt-3 text-xs font-black uppercase tracking-wider text-muted">Active Skills</p>
            <p className="mt-1 text-2xl font-black text-ink">{activeSkillsCount.toLocaleString()}</p>
            <p className="mt-0.5 text-[11px] font-medium text-muted">
              {skills.length.toLocaleString()} total canonical skills
            </p>
          </Link>

          <Link
            href="/admin/knowledge/roles"
            className="group rounded-2xl border-2 border-ink bg-white p-4 shadow-[4px_4px_0px_#0d0d0d] transition-transform hover:-translate-y-0.5"
          >
            <div className="flex items-center justify-between">
              <div className="flex size-10 items-center justify-center rounded-xl border-2 border-ink bg-[#FFE66D]">
                <UserCheck className="size-5 text-ink" />
              </div>
              <ArrowRight className="size-4 text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-ink" />
            </div>
            <p className="mt-3 text-xs font-black uppercase tracking-wider text-muted">Active Roles</p>
            <p className="mt-1 text-2xl font-black text-ink">{activeRolesCount.toLocaleString()}</p>
            <p className="mt-0.5 text-[11px] font-medium text-muted">
              {roles.length.toLocaleString()} total canonical roles
            </p>
          </Link>

          <Link
            href="/admin/knowledge/domains"
            className="group rounded-2xl border-2 border-ink bg-white p-4 shadow-[4px_4px_0px_#0d0d0d] transition-transform hover:-translate-y-0.5"
          >
            <div className="flex items-center justify-between">
              <div className="flex size-10 items-center justify-center rounded-xl border-2 border-ink bg-[#D0FFA4]">
                <Globe className="size-5 text-ink" />
              </div>
              <ArrowRight className="size-4 text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-ink" />
            </div>
            <p className="mt-3 text-xs font-black uppercase tracking-wider text-muted">Domains</p>
            <p className="mt-1 text-2xl font-black text-ink">{domains.length.toLocaleString()}</p>
            <p className="mt-0.5 text-[11px] font-medium text-muted">
              {activeDomainsCount.toLocaleString()} active domains
            </p>
          </Link>

          <Link
            href="/admin/knowledge/relationships"
            className="group rounded-2xl border-2 border-ink bg-white p-4 shadow-[4px_4px_0px_#0d0d0d] transition-transform hover:-translate-y-0.5"
          >
            <div className="flex items-center justify-between">
              <div className="flex size-10 items-center justify-center rounded-xl border-2 border-ink bg-[#FFB4D6]">
                <GitBranch className="size-5 text-ink" />
              </div>
              <ArrowRight className="size-4 text-muted transition-transform group-hover:translate-x-0.5 group-hover:text-ink" />
            </div>
            <p className="mt-3 text-xs font-black uppercase tracking-wider text-muted">
              Skill Relationships
            </p>
            <p className="mt-1 text-2xl font-black text-ink">
              {relationships.length.toLocaleString()}
            </p>
            <p className="mt-0.5 text-[11px] font-medium text-muted">
              {verifiedRelationshipsCount.toLocaleString()} verified edges
            </p>
          </Link>
        </div>
      )}

      {/* Quick Creation Actions */}
      <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-3">
        <h2 className="text-sm font-black text-ink">Quick Creation Actions</h2>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2 lg:grid-cols-4">
          <button
            type="button"
            onClick={() => setQuickModal("SKILL")}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl border-2 border-ink bg-[#7DF9FF] px-3.5 py-2.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] hover:bg-[#5ceeff] cursor-pointer"
          >
            <Plus className="size-4" />
            New Canonical Skill
          </button>
          <button
            type="button"
            onClick={() => setQuickModal("ROLE")}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl border-2 border-ink bg-[#FFE66D] px-3.5 py-2.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] hover:bg-[#ffd633] cursor-pointer"
          >
            <Plus className="size-4" />
            New Canonical Role
          </button>
          <button
            type="button"
            onClick={() => setQuickModal("RELATIONSHIP")}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl border-2 border-ink bg-[#FFB4D6] px-3.5 py-2.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] hover:bg-[#ff9bc8] cursor-pointer"
          >
            <Plus className="size-4" />
            New Skill Relationship
          </button>
          <button
            type="button"
            onClick={() => setQuickModal("DOMAIN")}
            className="inline-flex items-center justify-center gap-1.5 rounded-xl border-2 border-ink bg-[#D0FFA4] px-3.5 py-2.5 text-xs font-black text-ink shadow-[2px_2px_0px_#0d0d0d] hover:bg-[#b8ff75] cursor-pointer"
          >
            <Plus className="size-4" />
            New Industry Domain
          </button>
        </div>
      </section>

      {/* Recently Updated Records */}
      <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2 border-b-2 border-ink/10 pb-3">
          <div>
            <h2 className="flex items-center gap-2 text-sm font-black text-ink">
              <Clock className="size-4" />
              Recently Updated Records
            </h2>
            <p className="text-xs text-muted">
              Latest updates across Skills, Roles, and Relationships (Domains do not expose update timestamps in the SSKS API).
            </p>
          </div>
        </div>

        {isRefreshing ? (
          <div className="flex items-center justify-center gap-2 p-8 text-xs font-bold text-muted">
            <Loader2 className="size-4 animate-spin text-ink" />
            <span>Loading recent knowledge updates...</span>
          </div>
        ) : errorInfo ? (
          <p className="p-6 text-center text-xs font-medium text-muted">
            Recent activity unavailable while SSKS overview data failed to load.
          </p>
        ) : recentRecords.length === 0 ? (
          <p className="rounded-xl border border-dashed border-ink/30 bg-[#FAF8F5] p-6 text-center text-xs font-medium text-muted">
            No canonical records found in SSKS yet. Use Quick Creation Actions above to add your first entry.
          </p>
        ) : (
          <div className="divide-y divide-ink/10">
            {recentRecords.map((rec) => (
              <div
                key={`${rec.kind}-${rec.id}`}
                className="flex flex-wrap items-center justify-between gap-2 py-2.5 text-xs"
              >
                <div className="flex min-w-0 items-center gap-2.5">
                  <span
                    className={`shrink-0 rounded border border-ink px-2 py-0.5 text-[10px] font-black text-ink ${rec.badgeClass}`}
                  >
                    {rec.kind}
                  </span>
                  <Link
                    href={rec.href}
                    className="truncate font-black text-ink hover:underline"
                  >
                    {rec.title}
                  </Link>
                  <span className="font-mono text-[11px] text-muted">{rec.id}</span>
                </div>
                <div className="flex items-center gap-2.5">
                  <span
                    className={`rounded border px-1.5 py-0.5 text-[10px] font-black ${getStatusBadgeClass(rec.status)}`}
                  >
                    {rec.status}
                  </span>
                  <span className="text-[11px] font-medium text-muted">
                    {formatDateTimeShort(rec.updatedAt)}
                  </span>
                </div>
              </div>
            ))}
          </div>
        )}
      </section>

      {quickModal === "SKILL" && (
        <SkillFormModal
          mode="create"
          domains={domains}
          onClose={() => setQuickModal(null)}
          onSuccess={(created) => {
            setQuickModal(null);
            setFeedback(`Created canonical skill "${created.preferred_name}" (${created.skill_id}).`);
            void reloadOverview();
          }}
        />
      )}
      {quickModal === "ROLE" && (
        <RoleFormModal
          mode="create"
          domains={domains}
          onClose={() => setQuickModal(null)}
          onSuccess={(created) => {
            setQuickModal(null);
            setFeedback(`Created canonical role "${created.preferred_name}" (${created.role_id}).`);
            void reloadOverview();
          }}
        />
      )}
      {quickModal === "DOMAIN" && (
        <DomainFormModal
          mode="create"
          onClose={() => setQuickModal(null)}
          onSuccess={(created) => {
            setQuickModal(null);
            setFeedback(`Created domain "${created.name}" (${created.domain_id}).`);
            void reloadOverview();
          }}
        />
      )}
      {quickModal === "RELATIONSHIP" && (
        <RelationshipFormModal
          mode="create"
          sources={sources}
          onClose={() => setQuickModal(null)}
          onSuccess={(created) => {
            setQuickModal(null);
            setFeedback(
              `Created ${created.relationship_type} relationship (${created.source_skill_id} -> ${created.target_skill_id}).`,
            );
            void reloadOverview();
          }}
        />
      )}
    </div>
  );
}
