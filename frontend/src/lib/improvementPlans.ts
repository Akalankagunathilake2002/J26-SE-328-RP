import "server-only";

import { authRequestAsUser } from "@/lib/auth";

// Improvement plans: a C03 readiness analysis turned into learning in the Edu Assistant (learning service
// /api/v1/learning/improvement-plans). Called by the Next.js server with the student's own session token;
// the learning service fetches the analysis from C03 as that student.

export type PlanStage = { best_percent: number | null; mastered: boolean };

export type PlanSkill = {
  skillId: string;
  skillName: string;
  priorityRank?: number | null;
  learningPriority?: number | null;
  gap?: number | null;
  gapLevel?: string | null;
  currentProficiencyLevel?: string | null;
  requiredProficiencyLevel?: string | null;
  evidenceSource?: string | null;
  confidence?: number | null;
  stages: Record<"beginner" | "intermediate" | "advanced", PlanStage>;
  completed: boolean;
  next_stage: "beginner" | "intermediate" | "advanced" | null;
  /** This plan's own record: lessons studied in it and when (other plans for the same skill count separately) */
  lessons_studied?: number;
  last_studied_at?: string | null;
};

export type ImprovementPlan = {
  plan_id: string;
  analysis_id: string;
  target_role: string;
  analysis_type: string | null;
  career_level: string | null;
  readiness_score: number | null;
  created_at: string | null;
  skills: PlanSkill[];
  skills_completed: number;
  reviews_due: number;
  resumed?: boolean;
};

const BASE = "/api/v1/learning/improvement-plans";

export async function startPlan(analysisId: string, selectedSkillIds: string[]): Promise<ImprovementPlan> {
  const res = await authRequestAsUser(BASE, {
    method: "POST",
    body: JSON.stringify({ analysis_id: analysisId, selected_skill_ids: selectedSkillIds }),
  });
  return res.json();
}

export async function getPlan(planId: string): Promise<ImprovementPlan> {
  return (await authRequestAsUser(`${BASE}/${encodeURIComponent(planId)}`)).json();
}

export async function planForAnalysis(analysisId: string): Promise<ImprovementPlan | null> {
  return (await authRequestAsUser(`${BASE}?analysis_id=${encodeURIComponent(analysisId)}`)).json();
}
