"use client";

import { KeyRound } from "lucide-react";

import type {
  KnowledgeSourceItem,
  RoleExternalIdItem,
  SkillExternalIdItem,
} from "@/lib/ssksApi";

interface EntityExternalIdsSectionProps {
  externalIds: (SkillExternalIdItem | RoleExternalIdItem)[];
  sources: KnowledgeSourceItem[];
}

export function EntityExternalIdsSection({ externalIds, sources }: EntityExternalIdsSectionProps) {
  const sourceMap = new Map(sources.map((s) => [s.source_id, s]));

  return (
    <section className="rounded-2xl border-2 border-ink bg-white p-5 shadow-[4px_4px_0px_#0d0d0d] space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2 border-b-2 border-ink/10 pb-3">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-black text-ink">
            <KeyRound className="size-4" />
            External Identifiers ({externalIds.length})
          </h3>
          <p className="text-xs text-muted">
            Cross-taxonomy source mappings synced from ESCO/external catalogues (read-only in current SSKS API).
          </p>
        </div>
      </div>

      {externalIds.length === 0 ? (
        <p className="rounded-xl border border-dashed border-ink/30 bg-[#FAF8F5] p-4 text-center text-xs font-medium text-muted">
          No external taxonomy identifiers recorded for this canonical entity.
        </p>
      ) : (
        <div className="overflow-x-auto">
          <table className="w-full border-collapse text-left text-xs">
            <thead>
              <tr className="border-b-2 border-ink bg-[#FAF8F5] text-[10px] font-black uppercase tracking-wider text-muted">
                <th className="px-3 py-2">Source</th>
                <th className="px-3 py-2">External Identifier</th>
                <th className="px-3 py-2">Record UUID</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-ink/10">
              {externalIds.map((row) => {
                const src = sourceMap.get(row.source_id);
                return (
                  <tr key={row.external_id} className="hover:bg-[#FAF8F5]">
                    <td className="px-3 py-2.5 font-bold text-ink">
                      {src ? `${src.source_code} — ${src.source_name}` : row.source_id}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-ink break-all">
                      {row.external_identifier}
                    </td>
                    <td className="px-3 py-2.5 font-mono text-[11px] text-muted">
                      {row.external_id}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
