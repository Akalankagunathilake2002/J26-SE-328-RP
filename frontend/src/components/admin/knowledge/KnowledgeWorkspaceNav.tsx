"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import {
  BookOpen,
  ChevronRight,
  GitBranch,
  Globe,
  LayoutGrid,
  UserCheck,
} from "lucide-react";

export interface KnowledgeBreadcrumb {
  label: string;
  href?: string;
}

interface KnowledgeWorkspaceNavProps {
  breadcrumbs?: KnowledgeBreadcrumb[];
}

const SECTION_LINKS = [
  { href: "/admin/knowledge", label: "Overview", icon: LayoutGrid, exact: true },
  { href: "/admin/knowledge/skills", label: "Skills", icon: BookOpen, exact: false },
  { href: "/admin/knowledge/roles", label: "Roles", icon: UserCheck, exact: false },
  { href: "/admin/knowledge/relationships", label: "Relationships", icon: GitBranch, exact: false },
  { href: "/admin/knowledge/domains", label: "Domains", icon: Globe, exact: false },
];

export function KnowledgeWorkspaceNav({ breadcrumbs = [] }: KnowledgeWorkspaceNavProps) {
  const pathname = usePathname() || "/admin/knowledge";

  return (
    <div className="space-y-2.5">
      {breadcrumbs.length > 0 && (
        <nav aria-label="Breadcrumb" className="flex flex-wrap items-center gap-1 text-xs font-bold text-muted">
          <Link href="/admin" className="hover:text-ink hover:underline">
            Admin
          </Link>
          {breadcrumbs.map((crumb, idx) => (
            <span key={`${crumb.label}-${idx}`} className="inline-flex items-center gap-1">
              <ChevronRight className="size-3.5 text-muted/70" />
              {crumb.href ? (
                <Link href={crumb.href} className="hover:text-ink hover:underline">
                  {crumb.label}
                </Link>
              ) : (
                <span className="font-black text-ink">{crumb.label}</span>
              )}
            </span>
          ))}
        </nav>
      )}

      <div className="flex flex-wrap items-center gap-2 rounded-xl border-2 border-ink bg-white p-1.5 shadow-[3px_3px_0px_#0d0d0d]">
        {SECTION_LINKS.map((item) => {
          const Icon = item.icon;
          const isActive = item.exact
            ? pathname === item.href
            : pathname === item.href || pathname.startsWith(`${item.href}/`);
          return (
            <Link
              key={item.href}
              href={item.href}
              className={`inline-flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-black transition-all ${
                isActive
                  ? "border-2 border-ink bg-[#FFE66D] text-ink shadow-[2px_2px_0px_#0d0d0d]"
                  : "border-2 border-transparent text-muted hover:border-ink/30 hover:bg-[#FAF8F5] hover:text-ink"
              }`}
            >
              <Icon className="size-3.5 shrink-0" />
              <span>{item.label}</span>
            </Link>
          );
        })}
      </div>
    </div>
  );
}
