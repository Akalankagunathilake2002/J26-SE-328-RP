"use client";

import React, { useState } from "react";
import {
  AlertCircle,
  CheckCircle2,
  ChevronLeft,
  ChevronRight,
  ClipboardCheck,
  Loader2,
  SkipForward,
  X,
} from "lucide-react";
import type {
  ProficiencyLevel,
  ProfileSkill,
  SkillProficiencyOut,
  SkillProficiencyUpdateItem,
} from "@/lib/profileApi";
import type { IndustryProfileRequirementItem } from "@/lib/readinessApi";

export type QuestionnaireChoice = ProficiencyLevel | "SKIP";

export interface ProficiencyQuestionnaireSkill {
  skillId: string;
  skillName: string;
  existingProficiencyLevel: string | null;
  existingProficiencySource: string | null;
}

const PROFICIENCY_OPTIONS: Array<{
  value: QuestionnaireChoice;
  label: string;
  description: string;
}> = [
  {
    value: "BEGINNER",
    label: "Beginner",
    description: "Foundational understanding; can apply core concepts with guidance.",
  },
  {
    value: "INTERMEDIATE",
    label: "Intermediate",
    description: "Works independently on standard tasks and solves common problems.",
  },
  {
    value: "ADVANCED",
    label: "Advanced",
    description: "Deep practical mastery; can architect solutions and guide others.",
  },
  {
    value: "SKIP",
    label: "Not Sure / Skip",
    description: "Leave this skill unassessed for now (recorded as NOT_ASSESSED).",
  },
];

/**
 * Identifies canonical target requirements that exist in the student's C02 profile
 * but lack an assessed proficiency level (missing or NOT_ASSESSED).
 * Evidence confidence is intentionally ignored so it is never treated as proficiency.
 */
export function extractSkillsNeedingProficiency(
  requirements: Pick<IndustryProfileRequirementItem, "skill_id" | "standard_name">[],
  studentSkills: Pick<ProfileSkill, "skill_id" | "name" | "proficiency_level" | "proficiency_source">[],
  authoritativeProficiencies?: Pick<
    SkillProficiencyOut,
    "skill_id" | "proficiency_level" | "proficiency_source"
  >[],
): ProficiencyQuestionnaireSkill[] {
  const studentById = new Map<
    string,
    Pick<ProfileSkill, "skill_id" | "name" | "proficiency_level" | "proficiency_source">
  >();
  for (const skill of studentSkills) {
    if (skill.skill_id) {
      studentById.set(skill.skill_id, skill);
    }
  }

  const authoritativeById = new Map<
    string,
    Pick<SkillProficiencyOut, "skill_id" | "proficiency_level" | "proficiency_source">
  >();
  for (const prof of authoritativeProficiencies || []) {
    if (prof.skill_id) {
      authoritativeById.set(prof.skill_id, prof);
    }
  }

  const seen = new Set<string>();
  const needingInput: ProficiencyQuestionnaireSkill[] = [];

  for (const req of requirements) {
    const skillId = req.skill_id;
    if (!skillId || seen.has(skillId)) {
      continue;
    }
    const studentSkill = studentById.get(skillId);
    // Only ask about skills that belong to the student's C02 profile.
    if (!studentSkill) {
      continue;
    }
    seen.add(skillId);

    const authRecord = authoritativeById.get(skillId);
    const level = authRecord?.proficiency_level ?? studentSkill.proficiency_level ?? null;
    const source = authRecord?.proficiency_source ?? studentSkill.proficiency_source ?? null;

    const hasAssessedLevel =
      typeof level === "string" &&
      level.trim().length > 0 &&
      source !== "NOT_ASSESSED";

    if (!hasAssessedLevel) {
      needingInput.push({
        skillId,
        skillName: studentSkill.name || req.standard_name,
        existingProficiencyLevel: level,
        existingProficiencySource: source,
      });
    }
  }

  return needingInput;
}

/**
 * Maps questionnaire selections into the exact C02 PUT /proficiency payload contract.
 */
export function buildProficiencyUpdatePayload(
  skills: Pick<ProficiencyQuestionnaireSkill, "skillId">[],
  answers: Record<string, QuestionnaireChoice>,
): SkillProficiencyUpdateItem[] {
  return skills.map((skill) => {
    const choice = answers[skill.skillId];
    if (choice === "BEGINNER" || choice === "INTERMEDIATE" || choice === "ADVANCED") {
      return {
        skill_id: skill.skillId,
        proficiency_level: choice,
        proficiency_source: "SELF_REPORTED",
      };
    }
    return {
      skill_id: skill.skillId,
      proficiency_level: null,
      proficiency_source: "NOT_ASSESSED",
    };
  });
}

interface ProficiencyQuestionnaireModalProps {
  isOpen: boolean;
  targetLabel: string;
  targetType: "ROLE" | "VACANCY";
  skills: ProficiencyQuestionnaireSkill[];
  submitting: boolean;
  errorMessage: string | null;
  onClose: () => void;
  onSubmit: (items: SkillProficiencyUpdateItem[]) => Promise<void> | void;
  onSkipAll: (items: SkillProficiencyUpdateItem[]) => Promise<void> | void;
}

export function ProficiencyQuestionnaireModal({
  isOpen,
  targetLabel,
  targetType,
  skills,
  submitting,
  errorMessage,
  onClose,
  onSubmit,
  onSkipAll,
}: ProficiencyQuestionnaireModalProps) {
  const [activeKey, setActiveKey] = useState("");
  const [currentIndex, setCurrentIndex] = useState(0);
  const [answers, setAnswers] = useState<Record<string, QuestionnaireChoice>>({});

  const nextKey = isOpen ? `${targetLabel}:${skills.length}` : "";
  if (nextKey !== activeKey) {
    setActiveKey(nextKey);
    if (isOpen) {
      setCurrentIndex(0);
      setAnswers({});
    }
  }

  if (!isOpen || skills.length === 0) {
    return null;
  }

  const safeIndex = Math.min(currentIndex, skills.length - 1);
  const activeSkill = skills[safeIndex];
  const selectedChoice = answers[activeSkill.skillId];

  const answeredCount = skills.filter((s) => {
    const val = answers[s.skillId];
    return val === "BEGINNER" || val === "INTERMEDIATE" || val === "ADVANCED";
  }).length;
  const skippedCount = skills.filter((s) => answers[s.skillId] === "SKIP").length;
  const completedCount = answeredCount + skippedCount;
  const progressPct = Math.round((completedCount / skills.length) * 100);

  const handleSelect = (choice: QuestionnaireChoice) => {
    setAnswers((prev) => ({
      ...prev,
      [activeSkill.skillId]: choice,
    }));
  };

  const handleSubmit = () => {
    void onSubmit(buildProficiencyUpdatePayload(skills, answers));
  };

  const handleSkipAll = () => {
    const allSkipped: Record<string, QuestionnaireChoice> = {};
    for (const s of skills) {
      allSkipped[s.skillId] = "SKIP";
    }
    void onSkipAll(buildProficiencyUpdatePayload(skills, allSkipped));
  };

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center p-4 bg-ink/60 backdrop-blur-[2px]"
      role="dialog"
      aria-modal="true"
      aria-labelledby="proficiency-questionnaire-title"
    >
      <div className="bg-white border-2 border-ink rounded-2xl shadow-[6px_6px_0px_#000] w-full max-w-xl overflow-hidden flex flex-col max-h-[90vh]">
        {/* Header */}
        <div className="bg-cream border-b-2 border-ink px-5 py-4 flex items-start justify-between gap-3">
          <div>
            <div className="flex items-center gap-2 flex-wrap">
              <ClipboardCheck className="size-5 text-ink shrink-0" />
              <h2
                id="proficiency-questionnaire-title"
                className="font-extrabold text-base sm:text-lg text-ink"
              >
                Self-Reported Proficiency Check
              </h2>
              <span className="px-2 py-0.5 rounded-md border border-ink bg-sun text-[10px] font-black uppercase tracking-wider text-ink">
                {targetType === "VACANCY" ? "Job Ad" : "Career Role"}
              </span>
            </div>
            <p className="text-xs font-semibold text-muted mt-1 truncate">
              Target: {targetLabel}
            </p>
          </div>
          <button
            type="button"
            onClick={onClose}
            disabled={submitting}
            aria-label="Close questionnaire"
            className="p-1.5 rounded-lg border-2 border-ink bg-white hover:bg-sand transition-colors cursor-pointer disabled:opacity-50"
          >
            <X className="size-4 text-ink" />
          </button>
        </div>

        {/* Body */}
        <div className="p-5 space-y-4 overflow-y-auto">
          {/* Self-reported disclaimer */}
          <div className="bg-[#fffbeb] border-2 border-ink rounded-xl px-3.5 py-2.5 text-xs font-semibold text-ink">
            These answers are saved to your profile as{" "}
            <span className="font-black">self-reported</span> proficiency, not
            independently verified assessments. You may skip any skill.
          </div>

          {/* Progress bar & counters */}
          <div className="space-y-1.5">
            <div className="flex items-center justify-between text-xs font-bold text-ink">
              <span>
                Skill {safeIndex + 1} of {skills.length} ({skills.length} requiring input)
              </span>
              <span className="text-muted">
                {answeredCount} rated · {skippedCount} skipped
              </span>
            </div>
            <div className="w-full h-2.5 bg-[#e2e8f0] border border-ink rounded-full overflow-hidden">
              <div
                className="h-full bg-lime transition-all duration-200"
                style={{ width: `${progressPct}%` }}
              />
            </div>
          </div>

          {/* Error banner */}
          {errorMessage && (
            <div className="bg-red-50 border-2 border-red-500 rounded-xl p-3 flex items-start gap-2.5 text-xs font-semibold text-red-800">
              <AlertCircle className="size-4 text-red-600 shrink-0 mt-0.5" />
              <span>{errorMessage}</span>
            </div>
          )}

          {/* Active skill question */}
          <div className="bg-cream/60 border-2 border-ink rounded-xl p-4 space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <h3 className="font-black text-base text-ink">{activeSkill.skillName}</h3>
              <span className="text-[11px] font-bold px-2 py-0.5 rounded-md border border-ink/40 bg-white text-muted">
                Current:{" "}
                {activeSkill.existingProficiencySource === "NOT_ASSESSED"
                  ? "Not Assessed"
                  : activeSkill.existingProficiencyLevel || "Not Provided"}
              </span>
            </div>

            <div className="grid grid-cols-1 gap-2">
              {PROFICIENCY_OPTIONS.map((option) => {
                const isSelected = selectedChoice === option.value;
                return (
                  <button
                    key={option.value}
                    type="button"
                    disabled={submitting}
                    onClick={() => handleSelect(option.value)}
                    className={`w-full text-left p-3 rounded-xl border-2 border-ink transition-all cursor-pointer flex items-start justify-between gap-3 ${
                      isSelected
                        ? option.value === "SKIP"
                          ? "bg-sand shadow-[2px_2px_0px_#000]"
                          : "bg-lime shadow-[2px_2px_0px_#000]"
                        : "bg-white hover:bg-cream"
                    }`}
                  >
                    <div>
                      <p className="text-sm font-extrabold text-ink">{option.label}</p>
                      <p className="text-xs font-medium text-muted mt-0.5">
                        {option.description}
                      </p>
                    </div>
                    {isSelected && <CheckCircle2 className="size-4 text-ink shrink-0 mt-0.5" />}
                  </button>
                );
              })}
            </div>
          </div>
        </div>

        {/* Footer */}
        <div className="bg-cream border-t-2 border-ink px-5 py-3.5 flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={submitting || safeIndex === 0}
              onClick={() => setCurrentIndex((idx) => Math.max(0, idx - 1))}
              className="px-3 py-2 rounded-xl border-2 border-ink bg-white text-xs font-bold text-ink flex items-center gap-1 cursor-pointer disabled:opacity-40 disabled:cursor-not-allowed"
            >
              <ChevronLeft className="size-4" />
              Back
            </button>
            {safeIndex < skills.length - 1 && (
              <button
                type="button"
                disabled={submitting}
                onClick={() => setCurrentIndex((idx) => Math.min(skills.length - 1, idx + 1))}
                className="px-3 py-2 rounded-xl border-2 border-ink bg-white text-xs font-bold text-ink flex items-center gap-1 cursor-pointer disabled:opacity-40"
              >
                Next
                <ChevronRight className="size-4" />
              </button>
            )}
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              disabled={submitting}
              onClick={handleSkipAll}
              className="px-3 py-2 rounded-xl border-2 border-ink bg-white hover:bg-sand text-xs font-bold text-ink flex items-center gap-1.5 cursor-pointer disabled:opacity-50"
            >
              <SkipForward className="size-3.5" />
              Skip All
            </button>
            <button
              type="button"
              disabled={submitting}
              onClick={handleSubmit}
              className="px-4 py-2 rounded-xl border-2 border-ink bg-sun hover:bg-butter shadow-[2px_2px_0px_#000] text-xs sm:text-sm font-black text-ink flex items-center gap-1.5 cursor-pointer disabled:opacity-60"
            >
              {submitting ? (
                <>
                  <Loader2 className="size-4 animate-spin" />
                  Saving...
                </>
              ) : (
                <span>Save &amp; Run Analysis</span>
              )}
            </button>
          </div>
        </div>
      </div>
    </div>
  );
}
