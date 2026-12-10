"use client";

import { useEffect, useRef, useState } from "react";
import { ChevronDown, Loader2, Search, X } from "lucide-react";

import { fetchSsksSkillsPage, type SkillItem } from "@/lib/ssksApi";
import { StatusBadge } from "@/components/admin/ui";
import { extractSsksErrorMessage } from "./knowledgeHelpers";

export interface AsyncSkillComboboxProps {
  value: string;
  selectedLabel?: string;
  onChange: (skill: SkillItem | null) => void;
  excludeSkillId?: string;
  placeholder?: string;
  searchPlaceholder?: string;
  ariaLabel?: string;
  disabled?: boolean;
  className?: string;
}

/** Server-backed skill selector querying up to 20 matching records without loading the full catalogue. */
export function AsyncSkillCombobox({
  value,
  selectedLabel,
  onChange,
  excludeSkillId,
  placeholder = "Select a skill…",
  searchPlaceholder = "Type skill name or ID (SK-…)…",
  ariaLabel = "Select canonical skill",
  disabled = false,
  className = "",
}: AsyncSkillComboboxProps) {
  const [isOpen, setIsOpen] = useState(false);
  const [query, setQuery] = useState("");
  const [debouncedQuery, setDebouncedQuery] = useState("");
  const [options, setOptions] = useState<SkillItem[]>([]);
  const [isLoading, setIsLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);
  const reqSeqRef = useRef(0);

  useEffect(() => {
    const timer = setTimeout(() => {
      setDebouncedQuery(query.trim());
    }, 220);
    return () => clearTimeout(timer);
  }, [query]);

  useEffect(() => {
    if (!isOpen) return;
    let active = true;
    const seq = ++reqSeqRef.current;

    const load = async () => {
      await Promise.resolve();
      if (!active || seq !== reqSeqRef.current) return;
      setIsLoading(true);
      setError(null);
      try {
        const res = await fetchSsksSkillsPage({
          limit: 20,
          offset: 0,
          search: debouncedQuery || undefined,
        });
        if (!active || seq !== reqSeqRef.current) return;
        setOptions(res.items);
      } catch (err) {
        if (!active || seq !== reqSeqRef.current) return;
        setOptions([]);
        setError(extractSsksErrorMessage(err, "Failed to search skills."));
      } finally {
        if (active && seq === reqSeqRef.current) {
          setIsLoading(false);
        }
      }
    };

    void load();
    return () => {
      active = false;
    };
  }, [isOpen, debouncedQuery]);

  useEffect(() => {
    if (!isOpen) return;
    function handleOutside(event: MouseEvent) {
      if (containerRef.current && !containerRef.current.contains(event.target as Node)) {
        setIsOpen(false);
      }
    }
    document.addEventListener("mousedown", handleOutside);
    return () => document.removeEventListener("mousedown", handleOutside);
  }, [isOpen]);

  const filteredOptions = excludeSkillId
    ? options.filter((s) => s.skill_id !== excludeSkillId)
    : options;

  return (
    <div ref={containerRef} className={`relative ${className}`}>
      <div className="flex min-h-10 items-center justify-between gap-2 rounded-[12px] border border-[#ddd7cb] bg-white px-3 py-1.5 text-sm transition-colors focus-within:border-[#5b3df5] focus-within:ring-4 focus-within:ring-[#5b3df5]/15">
        <button
          type="button"
          aria-label={ariaLabel}
          aria-expanded={isOpen}
          disabled={disabled}
          onClick={() => setIsOpen((prev) => !prev)}
          className="flex min-w-0 flex-1 items-center gap-2 text-left disabled:cursor-not-allowed disabled:opacity-60"
        >
          {value ? (
            <span className="flex min-w-0 items-center gap-1.5 truncate">
              <span className="shrink-0 rounded border border-[#e4dfd5] bg-[#faf8f5] px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#4a4752]">
                {value}
              </span>
              {selectedLabel && selectedLabel !== value && (
                <span className="truncate font-semibold text-[#1d1b24]">{selectedLabel}</span>
              )}
            </span>
          ) : (
            <span className="truncate text-[#8a877f]">{placeholder}</span>
          )}
        </button>

        <div className="flex shrink-0 items-center gap-1">
          {value && !disabled && (
            <button
              type="button"
              aria-label="Clear skill selection"
              onClick={() => {
                onChange(null);
                setQuery("");
              }}
              className="grid size-6 place-items-center rounded-full text-[#6b6979] hover:bg-[#f4f2ee] hover:text-[#141413]"
            >
              <X className="size-3.5" aria-hidden="true" />
            </button>
          )}
          <ChevronDown
            className={`size-4 text-[#8a877f] transition-transform ${isOpen ? "rotate-180" : ""}`}
            aria-hidden="true"
          />
        </div>
      </div>

      {isOpen && (
        <div className="absolute left-0 right-0 top-full z-40 mt-1.5 overflow-hidden rounded-[14px] border border-[#e4dfd5] bg-white shadow-[0_18px_40px_-16px_rgba(20,20,19,0.3)]">
          <div className="border-b border-[#efebe3] bg-[#faf8f5] p-2">
            <div className="relative">
              <Search
                className="pointer-events-none absolute left-2.5 top-1/2 size-3.5 -translate-y-1/2 text-[#8a877f]"
                aria-hidden="true"
              />
              <input
                type="text"
                autoFocus
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={searchPlaceholder}
                className="w-full rounded-[10px] border border-[#ddd7cb] bg-white py-1.5 pl-8 pr-2.5 text-xs text-[#1d1b24] placeholder:text-[#8a877f] outline-none focus:border-[#5b3df5]"
              />
            </div>
          </div>

          <div className="max-h-56 overflow-y-auto divide-y divide-[#efebe3]">
            {isLoading ? (
              <div className="flex items-center gap-2 px-3 py-3 text-xs text-[#5a5663]">
                <Loader2 className="size-3.5 animate-spin text-[#5b3df5]" aria-hidden="true" />
                <span>Searching skills…</span>
              </div>
            ) : error ? (
              <div className="px-3 py-2.5 text-xs text-[#842a2a]">{error}</div>
            ) : filteredOptions.length === 0 ? (
              <div className="px-3 py-3 text-center text-xs text-[#6b6979]">
                No matching skills found.
              </div>
            ) : (
              filteredOptions.map((skill) => {
                const isSelected = skill.skill_id === value;
                return (
                  <button
                    key={skill.skill_id}
                    type="button"
                    onClick={() => {
                      onChange(skill);
                      setIsOpen(false);
                      setQuery("");
                    }}
                    className={`flex w-full items-center justify-between gap-2 px-3 py-2 text-left text-xs transition-colors hover:bg-[#f7f5ff] ${
                      isSelected ? "bg-[#efe8ff] font-semibold" : ""
                    }`}
                  >
                    <span className="flex min-w-0 items-center gap-2">
                      <span className="shrink-0 rounded border border-[#e4dfd5] bg-[#faf8f5] px-1.5 py-0.5 font-mono text-[11px] font-semibold text-[#4a4752]">
                        {skill.skill_id}
                      </span>
                      <span className="truncate text-[#1d1b24]">{skill.preferred_name}</span>
                    </span>
                    <StatusBadge status={skill.status} />
                  </button>
                );
              })
            )}
          </div>
        </div>
      )}
    </div>
  );
}
