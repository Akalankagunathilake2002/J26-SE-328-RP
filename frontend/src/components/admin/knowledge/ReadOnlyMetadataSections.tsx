import type { ReactNode } from "react";
import { Database, Tag } from "lucide-react";

import type { KnowledgeSourceItem } from "@/lib/ssksApi";
import { EmptyState, ErrorState, LoadingState, StatusBadge } from "@/components/admin/ui";

export interface MetadataFact {
  label: string;
  value: ReactNode;
  mono?: boolean;
}

export function MetadataFactsCard({
  title = "Metadata",
  facts,
  description,
}: {
  title?: string;
  facts: MetadataFact[];
  description?: string | null;
}) {
  return (
    <section className="rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5">
      <h3 className="text-sm font-semibold text-[#141413]">{title}</h3>

      {description !== undefined && (
        <div className="mt-2.5 rounded-[12px] border border-[#efebe3] bg-[#faf8f5] px-3.5 py-2.5 text-sm leading-relaxed text-[#3b3845]">
          {description && description.trim() ? (
            description
          ) : (
            <span className="italic text-[#8a877f]">No description recorded.</span>
          )}
        </div>
      )}

      <dl className="mt-3.5 grid grid-cols-1 gap-3 text-xs sm:grid-cols-2">
        {facts.map((fact) => (
          <div key={fact.label} className="rounded-[12px] border border-[#efebe3] bg-[#faf8f5]/70 px-3 py-2.5">
            <dt className="font-medium text-[#6b6979]">{fact.label}</dt>
            <dd
              className={`mt-1 font-semibold text-[#1d1b24] break-words ${
                fact.mono ? "font-mono text-[12px]" : "text-sm"
              }`}
            >
              {fact.value}
            </dd>
          </div>
        ))}
      </dl>
    </section>
  );
}

export interface ReadOnlyAliasItem {
  alias_id: string;
  alias_text: string;
  normalized_alias: string;
  source_id: string | null;
  verification_status: string;
}

export function AliasesReadOnlySection({
  aliases,
  sourcesMap,
  isLoading,
  error,
}: {
  aliases: ReadOnlyAliasItem[];
  sourcesMap: Map<string, KnowledgeSourceItem>;
  isLoading: boolean;
  error: string | null;
}) {
  return (
    <section className="rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Tag className="size-4 text-[#5b3df5]" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-[#141413]">Aliases</h3>
        </div>
        {!isLoading && !error && (
          <span className="rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-0.5 text-xs font-semibold text-[#5a5663]">
            {aliases.length}
          </span>
        )}
      </div>

      <div className="mt-3">
        {isLoading ? (
          <LoadingState variant="inline" message="Loading aliases…" />
        ) : error ? (
          <ErrorState variant="banner" title="Could not load aliases" message={error} />
        ) : aliases.length === 0 ? (
          <EmptyState
            compact
            title="No aliases attached"
            description="Alias management is handled in a dedicated governance stage."
            className="border-dashed bg-[#faf8f5]/60"
          />
        ) : (
          <ul className="divide-y divide-[#efebe3] rounded-[12px] border border-[#efebe3]">
            {aliases.map((alias) => {
              const source = alias.source_id ? sourcesMap.get(alias.source_id) : undefined;
              return (
                <li
                  key={alias.alias_id}
                  className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-sm"
                >
                  <div className="min-w-0">
                    <p className="font-semibold text-[#1d1b24]">{alias.alias_text}</p>
                    <p className="text-xs text-[#6b6979]">
                      Normalized: <span className="font-mono">{alias.normalized_alias}</span>
                      {source ? ` · Source: ${source.source_name}` : ""}
                    </p>
                  </div>
                  <StatusBadge status={alias.verification_status} />
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}

export interface ReadOnlyExternalIdItem {
  external_id: string;
  source_id: string;
  external_identifier: string;
}

export function ExternalIdsReadOnlySection({
  externalIds,
  sourcesMap,
  isLoading,
  error,
}: {
  externalIds: ReadOnlyExternalIdItem[];
  sourcesMap: Map<string, KnowledgeSourceItem>;
  isLoading: boolean;
  error: string | null;
}) {
  return (
    <section className="rounded-[16px] border border-[#e4dfd5] bg-white p-4 sm:p-5">
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Database className="size-4 text-[#5b3df5]" aria-hidden="true" />
          <h3 className="text-sm font-semibold text-[#141413]">External Identifiers</h3>
        </div>
        {!isLoading && !error && (
          <span className="rounded-full border border-[#e4dfd5] bg-[#faf8f5] px-2.5 py-0.5 text-xs font-semibold text-[#5a5663]">
            {externalIds.length}
          </span>
        )}
      </div>

      <div className="mt-3">
        {isLoading ? (
          <LoadingState variant="inline" message="Loading external identifiers…" />
        ) : error ? (
          <ErrorState
            variant="banner"
            title="Could not load external identifiers"
            message={error}
          />
        ) : externalIds.length === 0 ? (
          <EmptyState
            compact
            title="No external identifiers linked"
            description="No external taxonomy mappings are attached to this entity."
            className="border-dashed bg-[#faf8f5]/60"
          />
        ) : (
          <ul className="divide-y divide-[#efebe3] rounded-[12px] border border-[#efebe3]">
            {externalIds.map((ext) => {
              const source = sourcesMap.get(ext.source_id);
              return (
                <li
                  key={ext.external_id}
                  className="flex flex-wrap items-center justify-between gap-2 px-3.5 py-2.5 text-sm"
                >
                  <div className="min-w-0">
                    <p className="font-mono text-xs font-semibold text-[#1d1b24] break-all">
                      {ext.external_identifier}
                    </p>
                    <p className="text-xs text-[#6b6979]">
                      {source
                        ? `${source.source_name} (${source.source_code} v${source.source_version})`
                        : `Source ${ext.source_id}`}
                    </p>
                  </div>
                  {source && <StatusBadge tone="neutral" label={source.source_code} />}
                </li>
              );
            })}
          </ul>
        )}
      </div>
    </section>
  );
}
