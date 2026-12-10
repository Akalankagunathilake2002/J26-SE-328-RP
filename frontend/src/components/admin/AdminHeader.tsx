"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { ChevronRight, LogOut, Menu, Settings } from "lucide-react";

import { logout } from "@/app/actions/auth";
import { resolveAdminRouteContext } from "./navigation";

export interface AdminHeaderProps {
  user: {
    full_name: string;
    email: string;
    role?: string;
  };
  title?: string;
  subtitle?: string;
  onOpenMobileNav?: () => void;
}

export function AdminHeader({
  user,
  title,
  subtitle,
  onOpenMobileNav,
}: AdminHeaderProps) {
  const pathname = usePathname() || "/admin";
  const context = resolveAdminRouteContext(pathname);
  const displayTitle = title ?? context.pageLabel;
  const displaySubtitle = subtitle ?? context.description;
  const displayName = user.full_name?.trim() || user.email || "Administrator";
  const initial = displayName.charAt(0).toUpperCase();
  const roleLabel = user.role ? user.role.toUpperCase() : null;

  return (
    <header className="sticky top-0 z-20 border-b border-[#e4dfd5] bg-white/90 px-4 py-3 backdrop-blur-sm sm:px-6 lg:px-8">
      <div className="flex items-center justify-between gap-4">
        <div className="flex min-w-0 items-center gap-3">
          {onOpenMobileNav && (
            <button
              type="button"
              onClick={onOpenMobileNav}
              aria-label="Open navigation menu"
              className="grid size-10 shrink-0 place-items-center rounded-[12px] border border-[#ddd7cb] bg-white text-[#1d1b24] transition-colors hover:border-[#b9b1a2] hover:bg-[#faf8f5] lg:hidden"
            >
              <Menu className="size-4.5" aria-hidden="true" />
            </button>
          )}

          <div className="min-w-0">
            <div className="flex items-center gap-1.5 text-xs font-semibold text-[#6b6979]">
              <span className="truncate text-[#5b3df5]">{context.sectionLabel}</span>
              <ChevronRight className="size-3.5 shrink-0 text-[#a19c92]" aria-hidden="true" />
              <span className="truncate text-[#1d1b24]">{displayTitle}</span>
            </div>
            <p className="mt-0.5 hidden truncate text-xs text-[#6b6979] sm:block">
              {displaySubtitle}
            </p>
          </div>
        </div>

        <div className="flex shrink-0 items-center gap-2.5">
          <Link
            href="/account"
            title="Account settings"
            className="flex min-h-10 items-center gap-2.5 rounded-[12px] border border-[#ddd7cb] bg-white px-2.5 py-1.5 transition-colors hover:border-[#c9b8ff] hover:bg-[#f7f5ff]"
          >
            <span
              aria-hidden="true"
              className="grid size-7 shrink-0 place-items-center rounded-full bg-[#efe8ff] text-xs font-bold text-[#4a2fd0]"
            >
              {initial}
            </span>
            <div className="hidden flex-col text-left sm:flex">
              <span className="max-w-[160px] truncate text-xs font-semibold leading-tight text-[#1d1b24]">
                {displayName}
              </span>
              {roleLabel && (
                <span className="text-[10px] font-bold uppercase tracking-[0.08em] leading-tight text-[#5b3df5]">
                  {roleLabel}
                </span>
              )}
            </div>
            <Settings className="size-3.5 shrink-0 text-[#6b6979]" aria-hidden="true" />
            <span className="sr-only">Account settings</span>
          </Link>

          <form action={logout} className="flex">
            <button
              type="submit"
              className="inline-flex min-h-10 items-center gap-2 rounded-[12px] border border-[#ddd7cb] bg-white px-3 text-xs font-semibold text-[#1d1b24] transition-colors hover:border-[#b9b1a2] hover:bg-[#faf8f5] focus-visible:outline-none focus-visible:ring-4 focus-visible:ring-[#5b3df5]/20"
              title="Sign out of admin session"
            >
              <LogOut className="size-3.5 shrink-0 text-[#5a5663]" aria-hidden="true" />
              <span className="hidden sm:inline">Log out</span>
            </button>
          </form>
        </div>
      </div>
    </header>
  );
}
