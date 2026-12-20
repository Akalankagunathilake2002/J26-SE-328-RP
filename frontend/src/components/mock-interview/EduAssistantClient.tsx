"use client";

import React, { useEffect, useState } from "react";
import PersonalizedLearningView from "./PersonalizedLearningView";
import { ragApi } from "@/lib/ragApi";
import SearchSelect from "./SearchSelect";
import type { ImprovementPlan } from "@/lib/improvementPlans";

interface EduAssistantClientProps {
  studentId: string;
  studentName: string;
  /** From /edu-assistant?learn=…&role=… (the interview report's "Learn this" links) */
  initialLearn?: string;
  initialRole?: string;
  /** From /edu-assistant?plan=… (C03's "Start Improvement Plan") */
  plan?: ImprovementPlan | null;
  planError?: string | null;
}

/** The Edu Assistant on its own page: the student picks the role to learn for (the mock interview sets it
 *  from the interview setup instead). */
export default function EduAssistantClient({ studentId, studentName, initialLearn, initialRole, plan, planError }: EduAssistantClientProps) {
  const [roles, setRoles] = useState<string[]>([]);
  const [role, setRole] = useState(initialRole ?? "");

  useEffect(() => {
    ragApi
      .getInterviewRoles()
      .then((r) => {
        const names = r.map((x) => x.role);
        setRoles(names);
        // A plan's role comes from C03; lessons are filtered by the curriculum's roles, so a role the
        // curriculum doesn't know would hide most material: teach from all roles instead
        if (plan && !names.includes(plan.target_role)) setRole((current) => (current === plan.target_role ? "" : current));
      })
      .catch(() => setRoles([]));
  }, [plan]);

  return (
    // mi-type: same typography as the mock interview page, see globals.css
    <div className="mi-type mx-auto max-w-[1440px] space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <label htmlFor="edu-role" className="text-sm font-bold text-ink">
          Learning for
        </label>
        <SearchSelect
          inputId="edu-role"
          className="min-w-64"
          value={role}
          onChange={setRole}
          placeholder="Search roles…"
          options={[{ value: "", label: "All roles" }, ...roles.map((r) => ({ value: r, label: r }))]}
        />
        <span className="text-xs text-muted">Topic suggestions follow the role you pick.</span>
      </div>

      {/* Remounts per role, so the greeting and suggested topics match it */}
      {planError && (
        <p role="alert" className="border-2 border-ink bg-pink/40 p-3 text-sm font-bold text-ink">
          {planError} Open it again from your readiness result.
        </p>
      )}

      <PersonalizedLearningView
        key={role || "all"}
        studentId={studentId}
        studentName={studentName}
        targetRole={role}
        skills={[]}
        learningPriority=""
        initialLearn={role === (initialRole ?? "") ? initialLearn : undefined}
        plan={plan ?? undefined}
      />
    </div>
  );
}
