"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { Loader2, Search, X } from "lucide-react";

import { fetchSsksSkills, type SkillItem } from "@/lib/ssksApi";

interface AsyncSkillPickerProps {
  label: string;
  value: string;
  selectedLabel?: string;
  onChange: (skillId: string, skill?: SkillItem) => void;
  excludeSkillId?: string;
  activeOnly?: boolean;
  disabled?: boolean;
  required?: boolean;
  placeholder?: string;
}

export function AsyncSkillPicker({
  label,
  value,
  selectedLabel,
  onChange,
  excludeSkillId,
  activeOnly = true,
  disabled = false,
  required = false,
  placeholder = "Search and select canonical skill...",
}: AsyncSkillPickerProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [options, setOptions] = useState<SkillItem[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [fetchError, setFetchError] = useState<string | null>(null);
  const [cachedName, setCachedName] = useState<string | undefined>(selectedLabel);
  const containerRef = useRef<HTMLDivElement>(null);
  const seqRef = useRef(0);

  const runLookup = useCallback(
    async (text: string) => {
      const reqId = ++seqRef.current;
      setIsLoading(true);
      setFetchError(null);
      try {
        const rows = await fetchSsksSkills({
          limit: 30,
          offset: 0,
          status: activeOnly ? "ACTIVE" : undefined,
          search: text.trim() || undefined,
        });
        if (seqRef.current === reqId) {
          setOptions(excludeSkillId ? rows.filter((r) => r.skill_id !== excludeSkillId) : rows);
        }
      } catch (err) {
        if (seqRef.current === reqId) {
          setFetchError(err instanceof Error ? err.message : "Failed to search skills");
          setOptions([]);
        }
      } finally {
        if (seqRef.current === reqId) {
          setIsLoading(false);
        }
      }
    },
    [activeOnly, excludeSkillId],
  );

  useEffect(() => {
    if (!isOpen) return;
    const timer = setTimeout(() => {
      void runLookup(query);
    }, 200);
    return () => clearTimeout(timer);
  }, [isOpen, query, runLookup]);

  useEffect(() => {
    function handleOutside(e: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setIsOpen(false);
      }
    }
    if (isOpen) document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [isOpen]);

  const displayName = selectedLabel || cachedName;

  return (
    <div className="relative" ref={containerRef}>
      <label className="block text-xs font-black text-ink">
        {label} {required && <span className="text-red-600">*</span>}
      </label>

      <div className="mt-1 flex items-center gap-1">
        <button
          type="button"
          disabled={disabled}
          onClick={() => setIsOpen((prev) => !prev)}
          className="flex w-full items-center justify-between gap-2 rounded-lg border-2 border-ink bg-white px-3 py-2 text-left text-xs font-bold text-ink hover:bg-[#fff9f2] disabled:opacity-50 cursor-pointer"
        >
          {value ? (
            <span className="flex items-center gap-1.5 truncate">
              <span className="rounded border border-ink/40 bg-[#FAF8F5] px-1.5 py-0.5 font-mono text-[11px]">
                {value}
              </span>
              {displayName && <span className="truncate">{displayName}</span>}
            </span>
          ) : (
            <span className="font-normal text-muted">{placeholder}</span>
          )}
          <Search className="size-3.5 shrink-0 text-muted" />
        </button>

        {value && !disabled && (
          <button
            type="button"
            onClick={() => {
              setCachedName(undefined);
              onChange("");
            }}
            className="rounded-lg border-2 border-ink bg-white p-2 text-muted hover:bg-[#ffbaba]/50 hover:text-ink cursor-pointer"
            title="Clear selected skill"
          >
            <X className="size-3.5" />
          </button>
        )}
      </div>

      {isOpen && (
        <div className="absolute left-0 right-0 top-full z-50 mt-1 overflow-hidden rounded-xl border-2 border-ink bg-white shadow-[4px_4px_0px_#0d0d0d]">
          <div className="border-b-2 border-ink/15 bg-[#FAF8F5] p-2">
            <div className="relative">
              <Search className="absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-muted" />
              <input
                type="text"
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Type skill name or ID..."
                className="w-full rounded-lg border border-ink bg-white py-1.5 pl-8 pr-7 text-xs font-medium text-ink focus:outline-none"
              />
              {isLoading && (
                <Loader2 className="absolute right-2.5 top-1/2 size-3.5 -translate-y-1/2 animate-spin text-muted" />
              )}
            </div>
          </div>

          <div className="max-h-52 overflow-y-auto divide-y divide-ink/10">
            {isLoading && options.length === 0 ? (
              <p className="p-3 text-center text-xs text-muted">Searching canonical skills...</p>
            ) : fetchError ? (
              <div className="p-3 text-center text-xs space-y-1.5 bg-[#ffbaba]/40">
                <p className="font-bold text-ink">{fetchError}</p>
                <button
                  type="button"
                  onClick={() => void runLookup(query)}
                  className="rounded border border-ink bg-white px-2.5 py-1 text-[11px] font-bold text-ink cursor-pointer"
                >
                  Retry
                </button>
              </div>
            ) : options.length === 0 ? (
              <p className="p-3 text-center text-xs text-muted">No matching skills found.</p>
            ) : (
              options.map((s) => (
                <button
                  key={s.skill_id}
                  type="button"
                  onClick={() => {
                    setCachedName(s.preferred_name);
                    onChange(s.skill_id, s);
                    setIsOpen(false);
                  }}
                  className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs hover:bg-[#fff9f2] cursor-pointer ${
                    value === s.skill_id ? "bg-[#FFE66D]/50 font-black" : ""
                  }`}
                >
                  <div className="min-w-0">
                    <p className="truncate font-bold text-ink">{s.preferred_name}</p>
                    <p className="font-mono text-[10px] text-muted">{s.skill_id}</p>
                  </div>
                  <span className="shrink-0 rounded border border-ink/30 bg-[#d0ffa4] px-1.5 py-0.5 text-[10px] font-black text-ink">
                    {s.status}
                  </span>
                </button>
              ))
            )}
          </div>
        </div>
      )}
    </div>
  );
}
