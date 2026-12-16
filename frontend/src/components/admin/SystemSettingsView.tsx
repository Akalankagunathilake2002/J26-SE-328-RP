"use client";

import { useState } from "react";
import { Compass, Cpu, GitBranch, Layers } from "lucide-react";

import type { EngineSettingsListResponse } from "@/lib/readinessApi";
import type { SsksSystemSettingsListResponse } from "@/lib/ssksApi";
import { PageHeader } from "@/components/admin/ui";
import { ReadinessSettingsView } from "@/components/admin/readiness/ReadinessSettingsView";
import { SsksSystemSettingsSection } from "@/components/admin/SsksSystemSettingsSection";

export type SystemSettingsSectionKey =
  | "readiness"
  | "ai-provider"
  | "entity-analysis"
  | "relationship-analysis";

export interface SystemSettingsViewProps {
  initialSection?: SystemSettingsSectionKey;
  initialReadinessResponse?: EngineSettingsListResponse;
  initialReadinessError?: string | null;
  initialSsksResponse?: SsksSystemSettingsListResponse | null;
  initialSsksError?: string | null;
}

const SECTION_TABS: Array<{
  key: SystemSettingsSectionKey;
  label: string;
  owner: string;
  icon: typeof Compass;
}> = [
  {
    key: "readiness",
    label: "Readiness Engine",
    owner: "C03",
    icon: Compass,
  },
  {
    key: "ai-provider",
    label: "AI Provider",
    owner: "Shared",
    icon: Cpu,
  },
  {
    key: "entity-analysis",
    label: "Candidate Entity Analysis",
    owner: "SSKS",
    icon: Layers,
  },
  {
    key: "relationship-analysis",
    label: "Candidate Relationship Analysis",
    owner: "SSKS",
    icon: GitBranch,
  },
];

export function SystemSettingsView({
  initialSection = "readiness",
  initialReadinessResponse,
  initialReadinessError = null,
  initialSsksResponse = null,
  initialSsksError = null,
}: SystemSettingsViewProps) {
  const [activeSection, setActiveSection] = useState<SystemSettingsSectionKey>(initialSection);

  return (
    <div className="space-y-6">
      <PageHeader
        eyebrow="Platform Administration"
        breadcrumbs={[
          { label: "Admin", href: "/admin" },
          { label: "System Settings" },
        ]}
        title={
          <>
            Skillaro System <em className="text-[#5b3df5]">Settings</em>
          </>
        }
        description="Centralised administration for Readiness Engine (C03) scoring and discovery settings, shared Gemini AI provider configuration, and SSKS candidate analysis limits."
      />

      <nav
        aria-label="System settings categories"
        className="flex flex-wrap gap-2 rounded-2xl border border-[#e4dfd5] bg-white p-2"
      >
        {SECTION_TABS.map((tab) => {
          const Icon = tab.icon;
          const isActive = activeSection === tab.key;
          return (
            <button
              key={tab.key}
              type="button"
              onClick={() => setActiveSection(tab.key)}
              aria-pressed={isActive}
              className={`inline-flex items-center gap-2 rounded-xl px-3.5 py-2 text-xs font-semibold transition ${
                isActive
                  ? "bg-[#5b3df5] text-white shadow-sm"
                  : "text-[#6f687a] hover:bg-[#f6f4ef] hover:text-[#17141f]"
              }`}
            >
              <Icon className="size-3.5 shrink-0" aria-hidden="true" />
              <span>{tab.label}</span>
              <span
                className={`rounded-md px-1.5 py-0.5 font-mono text-[10px] ${
                  isActive
                    ? "bg-white/20 text-white"
                    : "border border-[#e4dfd5] bg-[#faf8f5] text-[#6f687a]"
                }`}
              >
                {tab.owner}
              </span>
            </button>
          );
        })}
      </nav>

      {activeSection === "readiness" && (
        <ReadinessSettingsView
          embedded
          initialSettingsResponse={initialReadinessResponse}
          initialError={initialReadinessError}
        />
      )}

      {activeSection === "ai-provider" && (
        <SsksSystemSettingsSection
          category="AI_PROVIDER"
          initialResponse={initialSsksResponse}
          initialError={initialSsksError}
        />
      )}

      {activeSection === "entity-analysis" && (
        <SsksSystemSettingsSection
          category="ENTITY_ANALYSIS"
          initialResponse={initialSsksResponse}
          initialError={initialSsksError}
        />
      )}

      {activeSection === "relationship-analysis" && (
        <SsksSystemSettingsSection
          category="RELATIONSHIP_ANALYSIS"
          initialResponse={initialSsksResponse}
          initialError={initialSsksError}
        />
      )}
    </div>
  );
}
