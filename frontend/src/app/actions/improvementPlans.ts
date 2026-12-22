"use server";

import { AuthServiceError } from "@/lib/auth";
import { planForAnalysis, startPlan } from "@/lib/improvementPlans";

// For C03's result modal ("Start Improvement Plan"):
//
//   const res = await startImprovementPlan(analysisId, selectedSkillIds);
//   if (res.planId) router.push(`/edu-assistant?plan=${res.planId}`); else show(res.error);
//
// Calling it again for the same analysis resumes the student's plan (with the new selection).

export type StartPlanResult = { planId?: string; resumed?: boolean; error?: string };

const message = (e: unknown) => (e instanceof AuthServiceError ? e.message : "Something went wrong. Please try again.");

export async function startImprovementPlan(analysisId: string, selectedSkillIds: string[] = []): Promise<StartPlanResult> {
  if (!/^[0-9a-f-]{36}$/i.test(analysisId)) return { error: "That readiness analysis wasn't found." };
  try {
    const plan = await startPlan(analysisId, selectedSkillIds.filter((s) => typeof s === "string").slice(0, 20));
    return { planId: plan.plan_id, resumed: plan.resumed };
  } catch (e) {
    return { error: message(e) };
  }
}

export type ExistingImprovementPlan = {
  planId: string;
  skillsCompleted: number;
  skills: number;
  selectedSkillIds: string[];
};

/** The student's plan for an analysis, if they started one (for a "Continue plan" label) */
export async function improvementPlanFor(analysisId: string): Promise<ExistingImprovementPlan | null> {
  if (!/^[0-9a-f-]{36}$/i.test(analysisId)) return null;
  try {
    const plan = await planForAnalysis(analysisId);
    if (!plan) return null;
    const seen = new Set<string>();
    const selectedSkillIds: string[] = [];
    for (const skill of Array.isArray(plan.skills) ? plan.skills : []) {
      const id = typeof skill?.skillId === "string" ? skill.skillId.trim() : "";
      if (!id || seen.has(id)) continue;
      seen.add(id);
      selectedSkillIds.push(id);
    }
    return {
      planId: plan.plan_id,
      skillsCompleted: plan.skills_completed,
      skills: plan.skills.length,
      selectedSkillIds,
    };
  } catch {
    return null;
  }
}
