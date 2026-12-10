"use client";

import { useEffect, useState, type ReactNode } from "react";

import { AdminHeader } from "./AdminHeader";
import { AdminSidebar } from "./AdminSidebar";
import type { AdminNavBadgeCounts } from "./navigation";

export interface AdminShellProps {
  user: {
    full_name: string;
    email: string;
    role?: string;
  };
  badgeCounts?: AdminNavBadgeCounts;
  children: ReactNode;
}

export function AdminShell({ user, badgeCounts, children }: AdminShellProps) {
  const [mobileOpen, setMobileOpen] = useState(false);

  useEffect(() => {
    if (!mobileOpen) return;
    function handleKeyDown(event: KeyboardEvent) {
      if (event.key === "Escape") {
        setMobileOpen(false);
      }
    }
    window.addEventListener("keydown", handleKeyDown);
    return () => window.removeEventListener("keydown", handleKeyDown);
  }, [mobileOpen]);

  return (
    <div className="flex min-h-screen bg-[#f4f2ee] text-[#141413] lg:h-screen lg:overflow-hidden">
      <AdminSidebar
        badgeCounts={badgeCounts}
        mobileOpen={mobileOpen}
        onCloseMobile={() => setMobileOpen(false)}
      />

      <div className="flex min-w-0 flex-1 flex-col lg:h-screen">
        <AdminHeader
          user={user}
          onOpenMobileNav={() => setMobileOpen(true)}
        />
        <main className="flex-1 overflow-y-auto px-4 py-6 sm:px-6 lg:px-8">
          <div className="mx-auto max-w-6xl">{children}</div>
        </main>
      </div>
    </div>
  );
}
