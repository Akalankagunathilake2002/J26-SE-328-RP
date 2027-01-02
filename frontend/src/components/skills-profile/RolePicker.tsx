"use client";

import { useEffect, useState } from "react";
import { Loader2, Search, X } from "lucide-react";

import { profileApi, type RoleOption } from "@/lib/profileApi";

// C02 (F-07): the SSKS role a job belongs to. The student keeps their own job title; C02 suggests
// SSKS roles for it and the student chooses one (or none). Nothing is chosen for them.

interface RolePickerProps {
  /** The job title in the student's words: the first search. */
  position: string | null;
  roleId: string | null | undefined;
  roleName: string | null | undefined;
  onChange: (role: { role_id: string; role_name: string } | null) => void;
}

const INPUT =
  "h-10 w-full rounded-lg border-2 border-ink bg-white pl-9 pr-3 text-sm focus:outline-none focus:ring-2 focus:ring-[#b4c2fe]";
const CHIP =
  "inline-flex items-center gap-1.5 rounded-full border-2 border-ink bg-white px-3 py-1 text-sm font-bold shadow-[2px_2px_0px_#000] transition-transform hover:-translate-y-0.5";
const MATCH_LABELS: Record<RoleOption["match"], string | null> = {
  exact: "Best match",
  suggested: "Close",
  search: null,
};

export function RolePicker({ position, roleId, roleName, onChange }: RolePickerProps) {
  // Until the student types their own words, the search follows the job title
  const [typed, setTyped] = useState<string | null>(null);
  const words = (typed ?? position ?? "").trim();
  // The last answer, for the words it was asked for: older answers are ignored
  const [answer, setAnswer] = useState<{ words: string; options: RoleOption[]; error: string | null } | null>(null);
  const searching = !roleId && words.length >= 2;

  useEffect(() => {
    if (!searching) return;
    let cancelled = false;
    const timer = setTimeout(async () => {
      try {
        const found = await profileApi.searchRoles(words);
        if (!cancelled) setAnswer({ words, options: found.slice(0, 5), error: null });
      } catch {
        if (!cancelled)
          setAnswer({
            words,
            options: [],
            error: "Role search is unavailable right now. You can still save this job without a role.",
          });
      }
    }, 400);
    return () => {
      cancelled = true;
      clearTimeout(timer);
    };
  }, [words, searching]);

  const current = searching && answer?.words === words ? answer : null;
  const loading = searching && !current;
  const options = current?.options ?? [];
  const error = current?.error ?? null;

  if (roleId) {
    return (
      <div className="flex flex-wrap items-center gap-2 text-sm">
        <span>
          <span className="font-bold">{roleName ?? roleId}</span> <span className="text-muted">({roleId})</span>
        </span>
        <button type="button" className={CHIP} onClick={() => onChange(null)}>
          <X className="size-3.5" /> Remove role
        </button>
      </div>
    );
  }

  return (
    <div className="space-y-2">
      <div className="relative">
        <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-muted" />
        <input
          className={INPUT}
          value={typed ?? position ?? ""}
          placeholder="Search roles, e.g. Web Developer"
          aria-label="Search SSKS roles"
          onChange={(e) => setTyped(e.target.value)}
        />
      </div>
      {loading && (
        <p className="flex items-center gap-1.5 text-[13px] text-muted">
          <Loader2 className="size-3.5 animate-spin" /> Looking for matching roles…
        </p>
      )}
      {error && <p className="text-[13px] text-muted">{error}</p>}
      {!loading && !error && words.length >= 2 && options.length === 0 && (
        <p className="text-[13px] text-muted">No matching role. Try other words, or save without a role.</p>
      )}
      {options.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {options.map((option) => (
            <button
              key={option.role_id}
              type="button"
              className={CHIP}
              onClick={() => onChange({ role_id: option.role_id, role_name: option.name })}
            >
              {option.name}
              {MATCH_LABELS[option.match] && (
                <span className="rounded-full bg-[#b4c2fe] px-1.5 text-[11px]">{MATCH_LABELS[option.match]}</span>
              )}
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
