"use client";

import React, { useEffect, useMemo, useState } from "react";
import PersonalizedLearningView from "./PersonalizedLearningView";
import { ragApi } from "@/lib/ragApi";
import SearchSelect from "./SearchSelect";
import type { ImprovementPlan } from "@/lib/improvementPlans";

/** What the plan tells the lessons and chat about the student: the plan's skills they already have some level
 *  in (with that level, from C03) and its open gaps in C03's priority order, most urgent first */
export function planContext(plan: ImprovementPlan | null | undefined): { skills: string[]; learningPriority: string } {
  if (!plan) return { skills: [], learningPriority: "" };
  const known = (level: string | null | undefined) => !!level && !/^(none|unknown|n\/a)$/i.test(level.trim());
  const skills = plan.skills
    .filter((s) => known(s.currentProficiencyLevel))
    .map((s) => `${s.skillName} (${s.currentProficiencyLevel})`);
  const open = plan.skills.filter((s) => !s.completed);
  const learningPriority = (open.length ? open : plan.skills).map((s) => s.skillName).join(", ");
  return { skills, learningPriority };
}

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
  const { skills, learningPriority } = useMemo(() => planContext(plan), [plan]);

  useEffect(() => {
    ragApi
      .getInterviewRoles()
      .then((r) => setRoles(r.map((x) => x.role)))
      .catch(() => setRoles([]));
  }, []);

  // The plan's role comes from C03 and stays selected even when the interview roles don't list it: the
  // learning service teaches it from all the curriculum's material when no documents are written for it
  const planRole = plan?.target_role;
  const options = [
    { value: "", label: "All roles" },
    ...(planRole && !roles.includes(planRole) ? [{ value: planRole, label: `${planRole} (your readiness analysis)` }] : []),
    ...roles.map((r) => ({ value: r, label: r })),
  ];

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
          options={options}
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
        skills={skills}
        learningPriority={learningPriority}
        initialLearn={role === (initialRole ?? "") ? initialLearn : undefined}
        plan={plan ?? undefined}
      />
    </div>
  );
}
